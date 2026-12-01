# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""英文词典：键为中文原文。"""
from .en_US_f26b import EN_F26B
from .en_US_f26c import EN_F26C
from .en_US_f26d import EN_F26D
from .en_US_f26d2a import EN_F26D2A
from .en_US_f26d2b import EN_F26D2B
from .en_US_f26e import EN_F26E
from .en_US_f26g import EN_F26G
EN = {
    "首页": "Home", "看盘": "Chart", "多图": "Multi-Chart", "自选": "Watchlist", "市场": "Market",
    "选币": "Screener", "预警": "Alerts", "账户": "Accounts", "持仓": "Positions",
    "合约数据": "Derivatives", "图表": "Charts", "资产": "Assets", "策略": "Strategy",
    "复盘": "Review", "主题": "Theme", "设置": "Settings",
    "显示主窗口": "Show Window", "切换深浅主题": "Toggle Dark/Light Theme", "退出": "Quit",
    "正在启动…": "Starting…", "专业数字货币看盘 · v{v}": "Pro crypto charting · v{v}",
    "外观": "Appearance", "网络代理": "Network Proxy", "行情": "Market Data", "交易安全": "Trading Safety",
    "数据": "Data", "关于": "About",
    "应用主题": "Theme", "切换浅色 / 深色 / 跟随系统": "Light / Dark / Follow system",
    "浅色": "Light", "深色": "Dark", "跟随系统": "Follow system",
    "主题色": "Accent color", "修改应用强调色": "Change the accent color",
    "默认颜色": "Default", "自定义颜色": "Custom", "选择颜色": "Choose",
    "绿涨红跌": "Green up / red down", "关闭则为红涨绿跌": "Off = red up / green down",
    "开": "On", "关": "Off", "启用代理": "Enable proxy", "访问受限地区的交易所时使用": "Use when exchanges are restricted in your region",
    "代理类型": "Proxy type", "HTTP 或 SOCKS5": "HTTP or SOCKS5", "代理地址": "Proxy address",
    "HTTP / SOCKS5 代理的主机与端口": "Host and port of the HTTP / SOCKS5 proxy",
    "默认交易所": "Default exchange", "启动时打开的交易所": "Exchange opened at startup",
    "默认周期": "Default timeframe", "K线默认时间周期": "Default candlestick timeframe",
    "启动默认页": "Start page", "下次启动时打开的页面": "Page opened at next launch",
    "首页（市场概览）": "Home (market overview)",
    "使用测试网 / 模拟盘": "Use testnet / demo trading", "开发阶段默认开启": "On by default",
    "下单二次确认": "Confirm orders", "每次下单前弹出确认": "Ask for confirmation before every order",
    "数据目录": "Data folder", "打开": "Open",
    "风险提示": "Risk warning",
    "回测与模拟结果不代表实盘；API Key 与钱包私钥仅在本机加密存储；默认使用测试网/模拟盘":
        "Backtests and simulations do not represent live results; API keys and wallet keys are stored encrypted on this machine only; testnet/demo is used by default",
    "开源许可": "Open-source license",
    "界面基于 PySide6 与 PySide6-Fluent-Widgets（GPLv3，非商业用途）": "UI built on PySide6 and PySide6-Fluent-Widgets (GPLv3)",
    "语言 / Language": "Language / 语言", "界面语言，切换后重启生效": "Interface language; restart to apply",
    "跟随系统（非中文系统用英文）": "Follow system (English on non-Chinese systems)",
    "简体中文": "简体中文", "English": "English",
    "语言已更改": "Language changed", "重启 CryptoTrading 后生效": "Restart CryptoTrading to apply",
}
EN.update(EN_F26B)
EN.update(EN_F26C)
EN.update(EN_F26D)
EN.update(EN_F26D2A)
EN.update(EN_F26D2B)
EN.update(EN_F26E)
EN.update(EN_F26G)
