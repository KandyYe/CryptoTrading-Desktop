# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""应用配置（QConfig）。配置文件存放在用户目录，不进入仓库。

位置：环境变量 CRYPTOTRADING_HOME 指定的目录，否则 ~/.cryptotrading/（旧目录自动迁移，见 paths.py）。
注意：交易所 API Key 不放在这里，由账户模块单独加密存储（见 T01）。
"""
from __future__ import annotations

import os
from pathlib import Path

from .paths import resolve_home

from qfluentwidgets import (
    BoolValidator,
    ConfigValidator,
    ConfigItem,
    OptionsConfigItem,
    OptionsValidator,
    QConfig,
    RangeConfigItem,
    RangeValidator,
    qconfig,
)

EXCHANGES = ["okx", "binance", "bybit", "bitget"]
PERIODS = ["1m", "3m", "5m", "15m", "30m", "1h", "2h", "4h", "6h", "12h", "1d", "1w", "1M"]
PROXY_TYPES = ["http", "socks5"]


class HostValidator(ConfigValidator):
    """主机名/IP：去掉空白与协议前缀。"""

    def validate(self, value) -> bool:
        return isinstance(value, str) and " " not in value.strip()

    def correct(self, value):
        if not isinstance(value, str):
            return "127.0.0.1"
        v = value.strip()
        for p in ("http://", "https://", "socks5://", "socks5h://"):
            if v.lower().startswith(p):
                v = v[len(p):]
        return v.rstrip("/") or "127.0.0.1"


class AppConfig(QConfig):
    # 外观（themeMode / themeColor 由 QConfig 内置）
    # 网络代理（Binance 对部分地区受限）
    proxyEnabled = ConfigItem("Network", "ProxyEnabled", False, BoolValidator())
    proxyType = OptionsConfigItem("Network", "ProxyType", "http", OptionsValidator(PROXY_TYPES))
    proxyHost = ConfigItem("Network", "ProxyHost", "127.0.0.1", HostValidator())
    proxyPort = RangeConfigItem("Network", "ProxyPort", 7890, RangeValidator(1, 65535))
    # 行情
    defaultExchange = OptionsConfigItem("Market", "DefaultExchange", "okx", OptionsValidator(EXCHANGES))
    # 启动默认页：默认看盘（2026-11-20 起改用新键 StartPage2，旧的 "home" 设置不再沿用；设置页仍可改回首页）
    startPage = OptionsConfigItem("Ui", "StartPage2", "chart", OptionsValidator(["home", "chart"]))
    # 法律声明（F26e）：已同意的免责声明版本号 / 是否已确认过实盘风险
    disclaimerAccepted = ConfigItem("Legal", "DisclaimerAccepted", 0)
    liveRiskAck = ConfigItem("Legal", "LiveRiskAck", False, BoolValidator())
    autoUpdateCheck = ConfigItem("Update", "AutoCheck", True, BoolValidator())
    updateLastCheck = ConfigItem("Update", "LastCheck", 0)
    updateIgnored = ConfigItem("Update", "Ignored", "")
    language = OptionsConfigItem("Ui", "Language", "auto", OptionsValidator(["auto", "zh_CN", "en_US"]))
    defaultSymbol = ConfigItem("Market", "DefaultSymbol", "BTC/USDT")
    defaultPeriod = OptionsConfigItem("Market", "DefaultPeriod", "15m", OptionsValidator(PERIODS))
    upColorGreen = ConfigItem("Market", "UpColorGreen", True, BoolValidator())  # 绿涨红跌 / 红涨绿跌
    # 交易安全
    useTestnet = ConfigItem("Trade", "UseTestnet", True, BoolValidator())
    confirmOrder = ConfigItem("Trade", "ConfirmOrder", True, BoolValidator())

    def proxy_url(self) -> str | None:
        """返回 aiohttp/websockets 可用的代理 URL；未启用返回 None。"""
        if not self.get(self.proxyEnabled):
            return None
        return f"{self.get(self.proxyType)}://{self.get(self.proxyHost)}:{self.get(self.proxyPort)}"


cfg = AppConfig()


def config_dir() -> Path:
    """配置目录（CRYPTOTRADING_HOME 或 ~/.cryptotrading；首次使用时自动迁移旧目录，见 paths.py）。"""
    return resolve_home()


def config_path() -> Path:
    return config_dir() / "config.json"


def load_config() -> AppConfig:
    qconfig.load(str(config_path()), cfg)
    return cfg
