# CryptoTrading Desktop

[English](README.md) | **简体中文**

免费开源的数字货币桌面看盘、多交易所下单与复盘软件，基于 PySide6 + Fluent Design。支持 **OKX、Binance、Bybit、Bitget**。

![看盘](docs/screenshots/02_chart.png)

> ⚠️ **风险提示**：加密货币交易风险极高，可能损失全部本金。本软件不构成任何投资建议；实盘下单、机器人、跟单造成的盈亏由用户自行承担，建议先用模拟盘或测试网。请确认所在地法律允许加密货币交易。

## 下载

在 **[Releases](https://github.com/KandyYe/CryptoTrading-Desktop/releases)** 下载最新 Windows 版本，解压到任意可写目录（如 `D:\CryptoTrading`，不要放进 `C:\Program Files`），运行 `CryptoTrading.exe`。

- `*-lite-nuitka.zip`：用 Nuitka 编译为原生程序，启动快。
- 每个压缩包都附带 `.sha256` 校验文件，均由本仓库的 GitHub Actions 公开构建。
- 暂未代码签名，Windows SmartScreen 可能提示，点「更多信息 → 仍要运行」。

## 功能

- **看盘**：原生高性能 K 线，MA/EMA/BOLL/MACD/RSI/KDJ/Vegas/Donchian 等指标（参数可调），画线工具，多图布局。
- **行情**：市场列表、自选、选币（扫描与回测）、价格预警、合约数据（持仓量、资金费率）。
- **交易**：多交易所多账户一键下单，杠杆与止盈止损；持仓坞 REST 快照 + 私有 WebSocket 实时更新。
- **资产**：多账户资产汇总折合美元、占比饼图、盈亏日历、资产走势。
- **机器人**：AI 网格、DCA、指标策略、套利、CEX 与 DEX（Hyperliquid）跟单，本地引擎运行并记录日志。
- **复盘**：同步真实成交，统计盈亏和胜率，单笔复盘（带 K 线）、笔记、标签、报告。
- **通知**：Telegram、钉钉、微信。
- **其他**：深浅主题、English/简体中文、便携模式（数据都在 exe 旁的 `data/`）。

## 隐私与安全

- API Key **只在本机加密保存**，不上传任何服务器；软件没有后端，不收集任何数据。
- 建议 Key **只开交易权限，不开提现权限**，并在交易所绑定 IP。
- 软件只访问交易所接口，以及 GitHub（检查更新，可在设置中关闭）。

## 源码运行

```bash
pip install -r requirements.txt
python main.py
```

测试：`pip install -r requirements-dev.txt && QT_QPA_PLATFORM=offscreen pytest -q`
打包见 [packaging/README.md](packaging/README.md)，使用说明见 [docs/USER_GUIDE.md](docs/USER_GUIDE.md)。

## 捐赠

本软件免费。如果它对你有帮助，欢迎捐赠支持。**请务必使用与下表一致的网络，转错链无法找回。**

| 币种 | 网络 | 地址 |
|---|---|---|
| USDT | TRC20（波场） | `TVN21TR7Lhev6XMq1aEsB4BM1GDwViyvaY` |
| USDT | ERC20（以太坊） | `0x8E916E8933f763B999f10e390709F2F7841d0eF1` |
| ETH | 以太坊主网 | `0x8E916E8933f763B999f10e390709F2F7841d0eF1` |

软件内「设置 → 关于」也有相同地址和二维码。

## 许可证

Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>

以 [GNU GPL v3.0](LICENSE)（或更高版本）发布，第三方组件及其许可证见 [NOTICE](NOTICE)。

本软件按「原样」提供，不附带任何担保；作者不对使用本软件造成的任何交易损失负责。
