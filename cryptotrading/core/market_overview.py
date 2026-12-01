# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""首页市场概览数据（F22b）：恐惧贪婪、全市场市值与占比、稳定币/DeFi TVL、BTC/ETH 合约数据、榜单、山寨季指数。

- 数据源均为免费公开接口：alternative.me、CoinPaprika（CoinGecko 备用）、DefiLlama、交易所公共接口。
- 缓存：CRYPTOTRADING_HOME/data/overview.sqlite（kv 表保存各分区最近一次结果；snapshots 表每小时一条全局快照，
  用来累计 BTC/ETH 占比历史）。启动先读缓存，再后台刷新；失败时保留缓存并记录错误，绝不编造数据。
- 各分区刷新间隔见 TTL：恐惧贪婪每日、全局/合约 10 分钟、稳定币/TVL/山寨季 6 小时、榜单 5 分钟。
"""
from __future__ import annotations
from ..i18n import tr

import asyncio
import json
import math
import sqlite3
import time
from pathlib import Path

import aiohttp

from ..config import config_dir

SECTIONS = ("fng", "global", "stable", "tvl", "deriv", "tickers", "altseason")
TTL = {"fng": 86400, "global": 600, "stable": 21600, "tvl": 21600, "deriv": 600, "tickers": 300, "altseason": 21600}
SOURCES = {
    "fng": "alternative.me", "global": "CoinPaprika / CoinGecko", "stable": "DefiLlama", "tvl": "DefiLlama",
    "deriv": tr("交易所公开接口"), "tickers": tr("交易所公开接口"), "altseason": tr("本地计算（交易所日K）"),
}
STABLES = {"USDT", "USDC", "DAI", "TUSD", "FDUSD", "USDD", "BUSD", "USDE", "PYUSD", "USDP", "EUR", "USD1", "XUSD", "USDG"}

URL_FNG = "https://api.alternative.me/fng/?limit=365"
URL_PAPRIKA = "https://api.coinpaprika.com/v1/global"
URL_GECKO = "https://api.coingecko.com/api/v3/global"
URL_STABLE = "https://stablecoins.llama.fi/stablecoincharts/all?stablecoin=1"
URL_TVL = "https://api.llama.fi/v2/historicalChainTvl"


def section_key(name: str, exchange: str = "okx") -> str:
    """交易所相关分区的缓存键带上交易所，切换默认交易所不会读到别家的数据。"""
    return f"{name}:{exchange}" if name in ("deriv", "tickers", "altseason") else name


def fng_label(v: float) -> str:
    return (tr("极度恐惧") if v < 25 else tr("恐惧") if v < 45 else tr("中性") if v < 55 else tr("贪婪") if v < 75 else tr("极度贪婪"))


# ------------------------------------------------------------------ 解析（纯函数）
def _f(x, d=None):
    try:
        v = float(x)
        return v if math.isfinite(v) else d
    except (TypeError, ValueError):
        return d


def parse_fng(js: dict) -> list[list]:
    """-> [[ts_s, value], ...] 按时间升序。"""
    out = []
    for r in (js or {}).get("data", []):
        v, t = _f(r.get("value")), _f(r.get("timestamp"))
        if v is not None and t is not None:
            out.append([int(t), v])
    out.sort()
    if not out:
        raise ValueError(tr("恐惧贪婪数据为空"))
    return out


def parse_paprika(js: dict) -> dict:
    cap, vol, dom = _f(js.get("market_cap_usd")), _f(js.get("volume_24h_usd")), _f(js.get("bitcoin_dominance_percentage"))
    if cap is None or dom is None:
        raise ValueError(tr("CoinPaprika 返回缺少字段"))
    return {"cap": cap, "vol": vol, "btc": dom, "eth": None, "cap_chg": _f(js.get("market_cap_change_24h")),
            "source": "CoinPaprika"}


def parse_gecko(js: dict) -> dict:
    d = (js or {}).get("data") or {}
    cap = _f((d.get("total_market_cap") or {}).get("usd"))
    pct = d.get("market_cap_percentage") or {}
    if cap is None or _f(pct.get("btc")) is None:
        raise ValueError(tr("CoinGecko 返回缺少字段"))
    return {"cap": cap, "vol": _f((d.get("total_volume") or {}).get("usd")), "btc": _f(pct.get("btc")),
            "eth": _f(pct.get("eth")), "cap_chg": _f(d.get("market_cap_change_percentage_24h_usd")),
            "source": "CoinGecko"}


def merge_global(paprika: dict | None, gecko: dict | None) -> dict:
    """CoinPaprika 为主，CoinGecko 补 ETH 占比并作备用；都失败抛错。"""
    if not paprika and not gecko:
        raise ValueError(tr("CoinPaprika 与 CoinGecko 均不可用"))
    base = dict(paprika or gecko)
    if paprika and gecko:
        base["eth"] = gecko.get("eth")
        if base.get("cap_chg") is None:
            base["cap_chg"] = gecko.get("cap_chg")
        base["source"] = "CoinPaprika + CoinGecko"
    return base


def downsample(rows: list, n: int = 180) -> list:
    """等间隔抽样到至多 n 点（保留首尾）。"""
    if len(rows) <= n:
        return rows
    idx = sorted({round(i * (len(rows) - 1) / (n - 1)) for i in range(n)})
    return [rows[i] for i in idx]


def parse_stable(js: list, days: int = 365) -> list[list]:
    out = []
    for r in js or []:
        v = _f((r.get("totalCirculatingUSD") or {}).get("peggedUSD"))
        t = _f(r.get("date"))
        if v is not None and t is not None:
            out.append([int(t), v])
    out.sort()
    if not out:
        raise ValueError(tr("稳定币数据为空"))
    return out[-days:]


def parse_tvl(js: list, days: int = 365) -> list[list]:
    out = []
    for r in js or []:
        v, t = _f(r.get("tvl")), _f(r.get("date"))
        if v is not None and t is not None:
            out.append([int(t), v])
    out.sort()
    if not out:
        raise ValueError(tr("TVL 数据为空"))
    return out[-days:]


def rank_tickers(tickers, n: int = 10, min_quote_vol: float = 1_000_000.0) -> dict:
    """USDT 现货对榜单。tickers 为 Ticker 列表；返回 {gainers, losers, volume}，行为 [symbol,last,chg%,quote_vol]。"""
    rows = []
    for t in tickers:
        sym = getattr(t, "symbol", "")
        base, _, quote = sym.partition("/")
        if quote != "USDT" or base.upper() in STABLES or not t.last or not t.open24h:
            continue
        rows.append([sym, float(t.last), float(t.change_pct), float(t.quote_vol24h)])
    liquid = [r for r in rows if r[3] >= min_quote_vol]
    return {
        "gainers": sorted(liquid, key=lambda r: -r[2])[:n],
        "losers": sorted(liquid, key=lambda r: r[2])[:n],
        "volume": sorted(rows, key=lambda r: -r[3])[:n],
    }


def altseason_index(closes: dict[str, list[float]], btc: list[float], window: int = 90) -> dict:
    """山寨季指数：前 N 个币（剔除稳定币）在 window 天内涨幅跑赢 BTC 的比例（0–100）。
    >=75 视为山寨季，<=25 视为比特币季。closes: {符号: 日收盘序列}。"""
    if len(btc) <= window or not btc[-window - 1]:
        raise ValueError(tr("BTC 日线不足"))
    b = btc[-1] / btc[-window - 1] - 1
    beat = total = 0
    for sym, c in closes.items():
        if sym.split("/")[0].upper() in STABLES | {"BTC"} or len(c) <= window or not c[-window - 1]:
            continue
        total += 1
        beat += (c[-1] / c[-window - 1] - 1) > b
    if total < 5:
        raise ValueError(tr("可比较的币种不足"))
    return {"value": round(beat / total * 100, 1), "beat": beat, "total": total, "window": window,
            "btc_ret": round(b * 100, 2)}


def altseason_label(v: float) -> str:
    return tr("山寨季") if v >= 75 else tr("比特币季") if v <= 25 else tr("过渡期")


def deriv_summary(d) -> dict:
    """DerivData -> 首页用的精简结构：资金费率(%)、持仓量(最新/24h 变化%)、多空比。"""
    oi = [v for _, v in d.oi_hist]
    chg = None
    if len(oi) >= 2 and oi[0]:
        look = oi[-25] if len(oi) >= 25 else oi[0]
        chg = (oi[-1] / look - 1) * 100 if look else None
    fh = d.funding_hist[-30:]
    return {"funding": d.funding_rate * 100, "oi": oi[-1] if oi else None, "oi_chg": chg,
            "ls": d.ls_hist[-1][1] if d.ls_hist else None,
            "fhist": [[int(t // 1000), round(v * 100, 4)] for t, v in fh]}   # [ts_s, 资金费率%]


# ------------------------------------------------------------------ 缓存
class OverviewStore:
    def __init__(self, path: Path | None = None):
        if path is None:
            d = Path(config_dir()) / "data"
            d.mkdir(parents=True, exist_ok=True)
            path = d / "overview.sqlite"
        self.path = Path(path)
        self.db = sqlite3.connect(str(self.path))
        self.db.execute("CREATE TABLE IF NOT EXISTS kv(key TEXT PRIMARY KEY, ts INTEGER, payload TEXT, error TEXT)")
        self.db.execute("CREATE TABLE IF NOT EXISTS snapshots(hour INTEGER PRIMARY KEY, btc REAL, eth REAL, cap REAL, vol REAL)")
        self.db.commit()

    def get(self, key: str):
        r = self.db.execute("SELECT ts, payload, error FROM kv WHERE key=?", (key,)).fetchone()
        if not r:
            return None
        return {"ts": r[0], "data": json.loads(r[1]) if r[1] else None, "error": r[2]}

    def put(self, key: str, data, ts: int | None = None):
        self.db.execute("INSERT OR REPLACE INTO kv VALUES(?,?,?,?)",
                        (key, int(ts or time.time()), json.dumps(data, ensure_ascii=False), None))
        self.db.commit()

    def put_error(self, key: str, err: str):
        """记录错误但保留旧数据与旧时间戳。"""
        r = self.db.execute("SELECT ts, payload FROM kv WHERE key=?", (key,)).fetchone()
        self.db.execute("INSERT OR REPLACE INTO kv VALUES(?,?,?,?)", (key, r[0] if r else 0, r[1] if r else None, err[:200]))
        self.db.commit()

    def is_stale(self, key: str, now: float | None = None) -> bool:
        r = self.get(key)
        if not r or not r["data"] or r["error"]:
            return True
        return (now or time.time()) - r["ts"] >= TTL[key.split(":")[0]]

    def add_snapshot(self, g: dict, ts: int | None = None):
        hour = int((ts or time.time()) // 3600 * 3600)
        self.db.execute("INSERT OR REPLACE INTO snapshots VALUES(?,?,?,?,?)",
                        (hour, g.get("btc"), g.get("eth"), g.get("cap"), g.get("vol")))
        self.db.commit()

    def snapshots(self, since: int = 0) -> list[list]:
        return [list(r) for r in self.db.execute(
            "SELECT hour, btc, eth, cap, vol FROM snapshots WHERE hour>=? ORDER BY hour", (since,))]

    def close(self):
        self.db.close()


# ------------------------------------------------------------------ 抓取
async def _get_json(sess: aiohttp.ClientSession, url: str, proxy: str | None):
    async with sess.get(url, proxy=proxy or None, timeout=aiohttp.ClientTimeout(total=20)) as r:
        if r.status != 200:
            raise RuntimeError(f"HTTP {r.status}")
        return await r.json(content_type=None)


async def fetch_section(name: str, proxy: str | None = None, exchange: str = "okx"):
    """抓取单个分区，返回可 JSON 化的数据；失败抛异常。"""
    if name in ("fng", "global", "stable", "tvl"):
        async with aiohttp.ClientSession() as s:
            if name == "fng":
                return parse_fng(await _get_json(s, URL_FNG, proxy))
            if name == "stable":
                return downsample(parse_stable(await _get_json(s, URL_STABLE, proxy)), 200)
            if name == "tvl":
                return downsample(parse_tvl(await _get_json(s, URL_TVL, proxy)), 200)
            res = await asyncio.gather(_get_json(s, URL_PAPRIKA, proxy), _get_json(s, URL_GECKO, proxy),
                                       return_exceptions=True)
            p = g = None
            try:
                p = parse_paprika(res[0]) if not isinstance(res[0], Exception) else None
            except Exception:  # noqa: BLE001
                p = None
            try:
                g = parse_gecko(res[1]) if not isinstance(res[1], Exception) else None
            except Exception:  # noqa: BLE001
                g = None
            return merge_global(p, g)
    from ..exchanges import create_adapter
    if name == "deriv":
        from .derivatives import fetch_derivatives
        out = {}
        for base in ("BTC", "ETH"):
            out[base] = deriv_summary(await fetch_derivatives(exchange, f"{base}/USDT", proxy, "1h"))
        return out
    ad = create_adapter(exchange, proxy)
    if name == "tickers":
        return rank_tickers(await ad.fetch_tickers("spot"))
    if name == "altseason":
        tk = rank_tickers(await ad.fetch_tickers("spot"), n=60)["volume"]
        syms = [r[0] for r in tk if r[0].split("/")[0] != "BTC"][:49]
        sem = asyncio.Semaphore(5)

        async def close_of(sym):
            async with sem:
                cs = await ad.fetch_candles(sym, "1d", limit=95)
                return sym, [c.close for c in cs]
        got = await asyncio.gather(*(close_of(s) for s in syms), return_exceptions=True)
        closes = {r[0]: r[1] for r in got if not isinstance(r, Exception)}
        _, btc = await close_of("BTC/USDT")
        return altseason_index(closes, btc)
    raise KeyError(name)


async def refresh(store: OverviewStore, proxy: str | None = None, exchange: str = "okx",
                  force: bool = False, on_update=None, sections=SECTIONS, fetcher=fetch_section) -> dict[str, str | None]:
    """刷新过期（或 force）的分区；成功写缓存，失败写错误并保留旧数据。返回 {分区: 错误或 None}。"""
    result: dict[str, str | None] = {}

    async def one(name: str):
        key = section_key(name, exchange)
        if not force and not store.is_stale(key):
            return
        try:
            data = await asyncio.wait_for(fetcher(name, proxy, exchange), 90)
            store.put(key, data)
            if name == "global":
                store.add_snapshot(data)
            result[name] = None
        except Exception as e:  # noqa: BLE001
            msg = f"{type(e).__name__}: {e}"[:160]
            store.put_error(key, msg)
            result[name] = msg
        if on_update:
            on_update(name)

    await asyncio.gather(*(one(n) for n in sections))
    return result


# ------------------------------------------------------------------ 演示数据
def demo_overview() -> dict:
    """演示模式：与真实结构一致的固定数据（不联网）。"""
    now = int(time.time())
    day = 86400
    base = now // day * day
    fng = [[base - (364 - i) * day, float(round(50 + 35 * math.sin(i / 22) + 8 * math.sin(i / 5), 1))] for i in range(365)]
    fng[-1][1] = 12.0
    stable = [[base - (199 - i) * day, 1.52e11 + i * 1.3e8 + 3e9 * math.sin(i / 30)] for i in range(200)]
    tvl = [[base - (199 - i) * day, 9.0e10 + 2.2e10 * math.sin(i / 40) + i * 8e7] for i in range(200)]
    hours = now // 3600 * 3600
    snaps = [[hours - (47 - i) * 3600, 56.2 + 0.5 * math.sin(i / 8), 11.3 + 0.2 * math.sin(i / 6), 2.3e12, 3.1e11] for i in range(48)]
    tk = [["BTC/USDT", 57968.34, 0.7, 2.5e9], ["ETH/USDT", 3052.1, -0.9, 1.4e9], ["SOL/USDT", 142.6, 5.8, 6.1e8],
          ["DOGE/USDT", 0.1632, 8.2, 3.2e8], ["XRP/USDT", 0.512, -2.4, 2.9e8], ["BNB/USDT", 586.3, 1.1, 1.8e8],
          ["ADA/USDT", 0.391, -4.1, 1.2e8], ["AVAX/USDT", 26.4, 3.6, 9.6e7], ["LINK/USDT", 12.8, -3.3, 8.8e7],
          ["TON/USDT", 5.21, 6.4, 7.5e7], ["SUI/USDT", 1.44, -5.2, 6.4e7], ["PEPE/USDT", 0.0000092, 12.6, 5.9e7]]
    return {
        "fng": fng,
        "global": {"cap": 2.2994e12, "vol": 3.107e11, "btc": 56.67, "eth": 11.4, "cap_chg": -0.12, "source": tr("演示数据")},
        "stable": stable, "tvl": tvl, "snapshots": snaps,
        "deriv": {"BTC": {"funding": 0.0061, "oi": 8.4e9, "oi_chg": 2.3, "ls": 1.21,
                          "fhist": [[hours - (29 - i) * 28800, round(0.008 + 0.006 * math.sin(i / 3), 4)] for i in range(30)]},
                  "ETH": {"funding": -0.0034, "oi": 4.1e9, "oi_chg": -1.4, "ls": 0.93,
                          "fhist": [[hours - (29 - i) * 28800, round(0.001 + 0.007 * math.sin(i / 4 + 1), 4)] for i in range(30)]}},
        "tickers": {"gainers": sorted(tk, key=lambda r: -r[2])[:10], "losers": sorted(tk, key=lambda r: r[2])[:10],
                    "volume": sorted(tk, key=lambda r: -r[3])[:10]},
        "altseason": {"value": 34.0, "beat": 16, "total": 47, "window": 90, "btc_ret": 8.4},
    }
