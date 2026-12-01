# CryptoTrading Desktop

**English** | [简体中文](README.zh-CN.md)

A free, open-source desktop app for crypto charting, multi-exchange trading and trade review, built with PySide6 and Fluent Design. Supports **OKX, Binance, Bybit and Bitget**.

![Chart](docs/screenshots/02_chart.png)

> ⚠️ **Risk warning.** Crypto trading is extremely risky and you can lose all of your money. This software is not investment advice. Live orders, bots and copy trading are entirely at your own risk. Start with demo or testnet accounts. Check that crypto trading is legal where you live.

## Download

Get the latest Windows build from **[Releases](https://github.com/KandyYe/CryptoTrading-Desktop/releases)**. Unzip it to any writable folder, for example `D:\CryptoTrading` (not `C:\Program Files`), and run `CryptoTrading.exe`.

- `*-lite-nuitka.zip`: compiled to native code with Nuitka for fast startup.
- Every zip ships with a `.sha256` file. Builds come straight from GitHub Actions on this repository, so you can check the exact source each one was built from.
- The exe is not code-signed yet. Windows SmartScreen may warn you: click **More info → Run anyway**.

## Features

- **Charts**: native fast candlesticks, MA/EMA/BOLL/MACD/RSI/KDJ/Vegas/Donchian with editable parameters, drawing tools and multi-chart layouts.
- **Markets**: market tables, watchlist, a coin screener with scanning and backtesting, price alerts and derivatives data (open interest, funding).
- **Trading**: multi-exchange, multi-account one-click orders with leverage and TP/SL. A position dock combines REST snapshots with private WebSocket updates.
- **Assets**: balances across accounts valued in USD, an allocation pie, a PnL calendar and an equity history.
- **Bots**: AI grid, DCA, indicator strategies, arbitrage, and CEX and DEX (Hyperliquid) copy trading, all with a local engine and logs.
- **Trade review**: syncs your real fills, then shows PnL, win rate, per-trade review with candles, notes, tags and reports.
- **Notifications**: Telegram, DingTalk and WeChat.
- **Other**: light and dark themes, English and 简体中文, and portable mode (all data stays in `data/` next to the exe).

## Privacy and security

- Your API keys are **encrypted on your own computer** and never sent to any server. The app has no backend and collects no data.
- Use keys with **trade permission only**. Never enable withdrawals, and bind keys to your IP when the exchange allows it.
- The app talks only to exchange APIs, plus GitHub to check for updates (you can turn this off in Settings).

## Run from source

```bash
pip install -r requirements.txt
python main.py
```

Tests: `pip install -r requirements-dev.txt && QT_QPA_PLATFORM=offscreen pytest -q`

Windows packaging: see [packaging/README.md](packaging/README.md). The user guide (Chinese) is [docs/USER_GUIDE.md](docs/USER_GUIDE.md).

## Donate

CryptoTrading Desktop is free. If it helps you, donations keep it going. **Use the exact network shown: coins sent on the wrong chain can't be recovered.**

| Coin | Network | Address |
|---|---|---|
| USDT | TRC20 (TRON) | `TVN21TR7Lhev6XMq1aEsB4BM1GDwViyvaY` |
| USDT | ERC20 (Ethereum) | `0x8E916E8933f763B999f10e390709F2F7841d0eF1` |
| ETH | Ethereum | `0x8E916E8933f763B999f10e390709F2F7841d0eF1` |

The same addresses and QR codes are in the app under **Settings → About**.

## License

Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>

Licensed under the [GNU General Public License v3.0](LICENSE) or later. Third-party components and their licenses are listed in [NOTICE](NOTICE).

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND. THE AUTHOR IS NOT LIABLE FOR ANY TRADING LOSS OR DAMAGE ARISING FROM ITS USE.
