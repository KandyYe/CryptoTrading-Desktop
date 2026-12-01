# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""F20i 跟单·DEX（Hyperliquid）：排行榜 + 地址成交跟踪 + 本地镜像（模拟）或经 agent 钱包在 Hyperliquid 下单。

- 数据：Hyperliquid 公开接口（无需密钥）
  · 排行榜 GET https://stats-data.hyperliquid.xyz/Mainnet/leaderboard（leaderboardRows：ethAddress/accountValue/
    displayName/windowPerformances[[day|week|month|allTime, {pnl, roi, vlm}]]，文件较大，仅取前若干名）
  · POST {api}/info：userFills（成交，含 dir/px/sz/startPosition/time/tid）、allMids（中间价）
- 钱包：只保存 Hyperliquid API/agent 钱包私钥（只能交易，不能提现），Fernet 加密存本地（CRYPTOTRADING_HOME），绝不入库；
  界面提示用户不要填主钱包私钥。
- 下单：官方 hyperliquid-python-sdk（懒加载，缺失时给出安装提示）；默认测试网；演示模式用 DemoGateway，不会联网下单。
- 安全：开发与测试只用测试网/模拟；实盘需勾选风险协议；单笔上限/最大持仓由 CopySettings 限制。
"""
from __future__ import annotations
from ...i18n import tr

import json
import threading
import time
import uuid
from dataclasses import dataclass, field, asdict
from pathlib import Path

from .copytrade import (FEE, CopyEngine, CopyPos, CopySettings, Follow, Trader, _h)

MAIN_API = "https://api.hyperliquid.xyz"
TEST_API = "https://api.hyperliquid-testnet.xyz"
LEADERBOARD_URL = "https://stats-data.hyperliquid.xyz/Mainnet/leaderboard"
DISCLAIMER = tr("带单地址的历史业绩不代表未来收益；跟单存在亏损风险。仅授权交易、不授权提现。")
AUTH_TIP = tr("请使用 Hyperliquid 的 API（agent）钱包私钥：它只能交易，不能提现；不要填写主钱包私钥。私钥仅加密保存在本机，不会上传或写入代码仓库。")
DIRS = {"Open Long": ("open", "long"), "Open Short": ("open", "short"),
        "Close Long": ("close", "long"), "Close Short": ("close", "short")}
FLIPS = {"Long > Short": (("close", "long"), ("open", "short")), "Short > Long": (("close", "short"), ("open", "long"))}


def api_url(testnet: bool) -> str:
    return TEST_API if testnet else MAIN_API


def short_addr(a: str) -> str:
    return a[:6] + "…" + a[-4:] if len(a) > 12 else a


def valid_address(a: str) -> bool:
    a = (a or "").strip()
    if len(a) != 42 or not a.startswith("0x"):
        return False
    try:
        int(a[2:], 16)
        return True
    except ValueError:
        return False


def valid_private_key(k: str) -> bool:
    k = (k or "").strip()
    k = k[2:] if k.startswith("0x") else k
    if len(k) != 64:
        return False
    try:
        int(k, 16)
        return True
    except ValueError:
        return False


# ------------------------------------------------------------------ 排行榜
@dataclass
class DexLeader:
    address: str
    name: str
    account_value: float = 0.0
    day_pnl: float | None = None
    week_pnl: float | None = None
    week_roi: float | None = None
    month_pnl: float | None = None
    month_roi: float | None = None
    all_pnl: float | None = None
    source: str = "Hyperliquid"

    @property
    def id(self) -> str:
        return "hl-" + self.address.lower()


def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def parse_leaderboard(data: dict, limit: int = 100, min_value: float = 10000.0) -> list[DexLeader]:
    """leaderboardRows -> DexLeader；仅保留账户价值 ≥ min_value 且 30 天收益为正者，按 30 天收益率降序取前 limit。"""
    out = []
    for r in data.get("leaderboardRows") or []:
        addr = str(r.get("ethAddress") or "")
        if not valid_address(addr):
            continue
        av = _num(r.get("accountValue")) or 0.0
        if av < min_value:
            continue
        w = {}
        for it in r.get("windowPerformances") or []:
            try:
                w[it[0]] = it[1]
            except (IndexError, TypeError):
                pass
        g = lambda win, k: _num((w.get(win) or {}).get(k))
        month_roi = g("month", "roi")
        if month_roi is None or month_roi <= 0:
            continue
        out.append(DexLeader(addr, str(r.get("displayName") or short_addr(addr)), av, g("day", "pnl"), g("week", "pnl"),
                             g("week", "roi"), g("month", "pnl"), month_roi, g("allTime", "pnl")))
    out.sort(key=lambda x: -(x.month_roi or 0))
    return out[:limit]


def _http_json(url: str, body: dict | None = None, proxy: str = "", timeout: float = 15.0):
    import urllib.request
    handlers = [urllib.request.ProxyHandler({"http": proxy, "https": proxy})] if proxy else []
    op = urllib.request.build_opener(*handlers)
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers={"User-Agent": "CryptoTrading", "Content-Type": "application/json"})
    with op.open(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def fetch_leaderboard(proxy: str = "", fetch=None, limit: int = 100) -> list[DexLeader]:
    data = fetch(LEADERBOARD_URL) if fetch else _http_json(LEADERBOARD_URL, None, proxy, timeout=90)
    ls = parse_leaderboard(data, limit)
    if not ls:
        raise ConnectionError(tr("Hyperliquid 排行榜为空"))
    return ls


def info_post(body: dict, testnet: bool = False, proxy: str = "", fetch=None, timeout: float = 12.0):
    url = api_url(testnet) + "/info"
    return fetch(url, body) if fetch else _http_json(url, body, proxy, timeout)


def fetch_fills(address: str, testnet: bool = False, proxy: str = "", fetch=None) -> list[dict]:
    d = info_post({"type": "userFills", "user": address}, testnet, proxy, fetch)
    if not isinstance(d, list):
        raise ConnectionError(tr('userFills 返回异常：{v0}', v0=str(d)[:80]))
    return d


def fetch_mids(testnet: bool = False, proxy: str = "", fetch=None) -> dict[str, float]:
    d = info_post({"type": "allMids"}, testnet, proxy, fetch)
    out = {}
    for k, v in (d or {}).items():
        x = _num(v)
        if x is not None and not k.startswith("@") and not k.startswith("#"):
            out[k] = x
    return out


# ------------------------------------------------------------------ 成交 -> 事件
def fills_to_events(fills: list[dict], since_ms: int = 0, seen: set | None = None) -> list[dict]:
    """把新成交按 (oid, dir, coin) 聚合，转成镜像事件（按时间升序）。
    事件：action(open/close)、symbol(币名)、side、price(加权)、size、trader_notional、close_frac、time、tids。
    现货（币名以 @ 开头或含 /）、清算/结算等非开平方向一律忽略；多空翻转拆成平仓+开仓。"""
    seen = seen or set()
    groups: dict[tuple, dict] = {}
    for f in sorted(fills, key=lambda x: (x.get("time", 0), x.get("tid", 0))):
        coin = str(f.get("coin") or "")
        if not coin or coin.startswith("@") or "/" in coin:
            continue
        tid, t = f.get("tid"), int(f.get("time") or 0)
        if t <= since_ms or (tid is not None and tid in seen):
            continue
        d = str(f.get("dir") or "")
        px, sz = _num(f.get("px")), _num(f.get("sz"))
        if (d not in DIRS and d not in FLIPS) or not px or not sz or sz <= 0:
            continue
        key = (f.get("oid"), d, coin, f.get("hash") if f.get("oid") is None else None)
        g = groups.setdefault(key, {"coin": coin, "dir": d, "sz": 0.0, "val": 0.0, "time": t, "tids": [],
                                    "start": _num(f.get("startPosition")) or 0.0})
        g["sz"] += sz; g["val"] += px * sz; g["time"] = max(g["time"], t)
        if tid is not None:
            g["tids"].append(tid)
    evs = []
    for g in sorted(groups.values(), key=lambda x: x["time"]):
        px = g["val"] / g["sz"]
        seq = (DIRS[g["dir"]],) if g["dir"] in DIRS else FLIPS[g["dir"]]
        before = abs(g["start"])
        for i, (action, side) in enumerate(seq):
            sz = g["sz"] if g["dir"] in DIRS else (before if i == 0 else max(g["sz"] - before, 0.0))
            if sz <= 0:
                continue
            frac = 1.0
            if action == "close":
                frac = min(1.0, sz / before) if before > 0 else 1.0
            evs.append({"action": action, "symbol": g["coin"], "side": side, "price": px, "size": sz,
                        "trader_notional": px * sz, "close_frac": frac, "time": g["time"], "tids": g["tids"]})
    return evs


# ------------------------------------------------------------------ 演示数据
DEMO_NAMES = [tr("链上猎手"), tr("HL巨鲸01"), tr("BTC趋势派"), tr("永续套利者"), tr("ETH多头"), tr("山寨轮动"), tr("稳健复利"), tr("鲸鱼跟踪")]


def demo_leaders() -> list[DexLeader]:
    out = []
    for i, nm in enumerate(DEMO_NAMES * 3):
        import hashlib
        addr = "0x" + hashlib.md5(f"dex{i}".encode()).hexdigest() + hashlib.md5(f"dexb{i}".encode()).hexdigest()[:8]
        mroi = 0.05 + _h(f"dm{i}") * 0.9
        out.append(DexLeader(addr, nm if i < len(DEMO_NAMES) else f"{nm}{i // len(DEMO_NAMES) + 1}",
                             50000 + _h(f"dav{i}") * 5e6, (_h(f"dd{i}") - 0.4) * 30000, _h(f"dw{i}") * 200000,
                             _h(f"dwr{i}") * 0.3, mroi * 500000, mroi, mroi * 900000, tr("演示数据")))
    out.sort(key=lambda x: -(x.month_roi or 0))
    return out


def demo_fills(address: str, k: int, price_for) -> list[dict]:
    """地址在第 k 个时刻的确定性成交（0~1 条）。"""
    if _h(f"{address}:{k}") > 0.25:
        return []
    coin = ["BTC", "ETH", "SOL"][int(_h(f"{address}:c{k}") * 3) % 3]
    opening = _h(f"{address}:o{k}") < 0.58
    long_ = _h(f"{address}:d{k}") < 0.6
    px = price_for(coin, k)
    sz = round((500 + _h(f"{address}:n{k}") * 4500) / px, 4) or 0.0001
    d = ("Open " if opening else "Close ") + ("Long" if long_ else "Short")
    return [{"coin": coin, "px": str(px), "sz": str(sz), "side": "B" if (opening == long_) else "A", "time": int(time.time() * 1000),
             "startPosition": "0" if opening else str(sz * (1 if long_ else -1)), "dir": d, "oid": 10_000_000 + k,
             "tid": 90_000_000 + k, "hash": f"0xdemo{k}"}]


# ------------------------------------------------------------------ 授权钱包（本地加密）
@dataclass
class HLWallet:
    name: str
    account_address: str           # 主账户地址（持仓所在；agent 代其签名下单）
    agent_key: str = ""            # API/agent 钱包私钥（只授权交易）
    testnet: bool = True
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])

    def masked(self) -> str:
        k = self.agent_key[2:] if self.agent_key.startswith("0x") else self.agent_key
        return k[:4] + "****" + k[-4:] if len(k) > 8 else "****"


class WalletStore:
    def __init__(self, path=None, key_path=None):
        from ...config import config_dir
        from ..accounts import AccountStore
        d = config_dir()
        self.path = Path(path) if path else d / "hl_wallets.enc.json"
        # 与交易账户共用同一把本地密钥文件（chmod 600，不入库）
        self._store = AccountStore(path=d / "accounts.enc.json", key_path=key_path or d / "accounts.key")
        self.wallets: list[HLWallet] = []
        self.load()

    def load(self):
        self.wallets = []
        try:
            for d in json.loads(self.path.read_text("utf-8")):
                d["agent_key"] = self._store._dec(d.get("agent_key", ""))
                self.wallets.append(HLWallet(**d))
        except (OSError, ValueError, TypeError, KeyError):
            self.wallets = []
        except Exception:                    # 密钥不匹配等
            self.wallets = []

    def save(self):
        out = []
        for w in self.wallets:
            d = asdict(w); d["agent_key"] = self._store._enc(w.agent_key); out.append(d)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(out, ensure_ascii=False, indent=1), "utf-8")
        try:
            import os
            os.chmod(self.path, 0o600)
        except OSError:
            pass

    def add(self, w: HLWallet) -> HLWallet:
        if not w.name.strip():
            raise ValueError(tr("请填写名称"))
        if not valid_address(w.account_address):
            raise ValueError(tr("主账户地址格式不正确（0x 开头 42 位）"))
        if not valid_private_key(w.agent_key):
            raise ValueError(tr("API 钱包私钥格式不正确（64 位十六进制）"))
        w.account_address = w.account_address.strip(); w.agent_key = w.agent_key.strip()
        self.wallets.append(w); self.save()
        return w

    def remove(self, wid: str):
        self.wallets = [w for w in self.wallets if w.id != wid]; self.save()

    def get(self, wid: str) -> HLWallet | None:
        return next((w for w in self.wallets if w.id == wid), None)


# ------------------------------------------------------------------ 下单网关
class DemoGateway:
    """演示/测试用：不联网，只记录。"""
    def __init__(self, fail: bool = False):
        self.calls: list[tuple] = []; self.fail = fail

    def open(self, coin: str, side: str, qty: float):
        if self.fail:
            raise RuntimeError(tr("模拟下单失败"))
        self.calls.append(("open", coin, side, qty)); return {"status": "ok"}

    def close(self, coin: str, side: str, qty: float):
        if self.fail:
            raise RuntimeError(tr("模拟平仓失败"))
        self.calls.append(("close", coin, side, qty)); return {"status": "ok"}


class HyperliquidGateway:
    """经官方 SDK 在 Hyperliquid 下市价单（IOC，滑点 5%）。默认测试网；agent 钱包代主账户签名。"""

    def __init__(self, wallet: HLWallet, exchange=None):
        self.wallet = wallet
        self._ex = exchange

    def _exchange(self):
        if self._ex is None:
            try:
                from eth_account import Account
                from hyperliquid.exchange import Exchange
            except ImportError as e:                        # noqa: PERF203
                raise RuntimeError(tr("缺少 hyperliquid-python-sdk，请先执行 pip install hyperliquid-python-sdk")) from e
            acct = Account.from_key(self.wallet.agent_key)
            self._ex = Exchange(acct, api_url(self.wallet.testnet), account_address=self.wallet.account_address, timeout=12)
        return self._ex

    def _round(self, coin: str, qty: float) -> float:
        ex = self._exchange()
        try:
            dec = ex.info.asset_to_sz_decimals[ex.info.name_to_asset(coin)]
        except Exception:                                    # noqa: BLE001
            dec = 4
        return round(qty, dec)

    @staticmethod
    def _check(res):
        if not isinstance(res, dict) or res.get("status") != "ok":
            raise RuntimeError(tr('Hyperliquid 返回：{v0}', v0=str(res)[:120]))
        for st in (((res.get("response") or {}).get("data") or {}).get("statuses") or []):
            if isinstance(st, dict) and "error" in st:
                raise RuntimeError(tr('下单被拒绝：{v0}', v0=st['error']))
        return res

    def open(self, coin: str, side: str, qty: float):
        q = self._round(coin, qty)
        if q <= 0:
            raise RuntimeError(tr("数量舍入后为 0"))
        return self._check(self._exchange().market_open(coin, side == "long", q, None, 0.05))

    def close(self, coin: str, side: str, qty: float):
        q = self._round(coin, qty)
        if q <= 0:
            raise RuntimeError(tr("数量舍入后为 0"))
        return self._check(self._exchange().market_close(coin, q, None, 0.05))


# ------------------------------------------------------------------ 跟单引擎
@dataclass
class DexFollow(Follow):
    address: str = ""
    live: bool = False
    testnet: bool = True
    wallet_id: str = ""
    start_ms: int = 0
    last_fill_ms: int = 0
    seen_tids: list = field(default_factory=list)
    latencies: list = field(default_factory=list)       # 最近若干次跟单延迟 ms
    day_key: str = ""
    day_base_pnl: float = 0.0
    today_trades: int = 0

    @property
    def today_pnl(self) -> float:
        self.roll_day()
        return self.pnl - self.day_base_pnl

    def roll_day(self, now: float | None = None):
        k = time.strftime("%Y-%m-%d", time.localtime(now or time.time()))
        if k != self.day_key:
            self.day_key, self.day_base_pnl, self.today_trades = k, self.pnl, 0

    @property
    def mode_name(self) -> str:
        return tr("真实") if self.live else tr("模拟")

    @property
    def avg_latency(self) -> float | None:
        return sum(self.latencies) / len(self.latencies) if self.latencies else None


class DexEngine(CopyEngine):
    def __init__(self, path: str | Path | None = None):
        if path is None:
            from ...config import config_dir
            path = Path(config_dir()) / "copytrade_dex.json"
        self.lock = threading.RLock()
        self.history: list[float] = []
        super().__init__(path)

    # ---- 持久化 ----
    def _load(self):
        self.follows, self.favorites = [], set()
        try:
            d = json.loads(self.path.read_text("utf-8"))
            self.favorites = set(d.get("favorites", []))
            for x in d.get("follows", []):
                f = DexFollow(x["id"], Trader(**x["trader"]), CopySettings(**x["settings"]), x.get("mode", tr("模拟")),
                              x.get("state", "running"), x.get("realized", 0.0), x.get("fees", 0.0),
                              [CopyPos(**p) for p in x.get("positions", [])], x.get("trades", 0), x.get("skipped", 0),
                              x.get("logs", []), x.get("started", time.time()))
                f.last_price = x.get("last_price", {})
                for k in ("address", "live", "testnet", "wallet_id", "start_ms", "last_fill_ms", "seen_tids",
                          "latencies", "day_key", "day_base_pnl", "today_trades"):
                    if k in x:
                        setattr(f, k, x[k])
                self.follows.append(f)
        except (OSError, ValueError, KeyError, TypeError):
            self.follows, self.favorites = [], set()

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fs = []
        for f in self.follows:
            fs.append({"id": f.id, "trader": asdict(f.trader), "settings": asdict(f.settings), "mode": f.mode,
                       "state": f.state, "realized": f.realized, "fees": f.fees,
                       "positions": [asdict(p) for p in f.positions], "trades": f.trades, "skipped": f.skipped,
                       "logs": f.logs[-50:], "started": f.started, "last_price": f.last_price,
                       "address": f.address, "live": f.live, "testnet": f.testnet, "wallet_id": f.wallet_id,
                       "start_ms": f.start_ms, "last_fill_ms": f.last_fill_ms, "seen_tids": f.seen_tids[-300:],
                       "latencies": f.latencies[-50:], "day_key": f.day_key, "day_base_pnl": f.day_base_pnl,
                       "today_trades": f.today_trades})
        self.path.write_text(json.dumps({"favorites": sorted(self.favorites), "follows": fs}, ensure_ascii=False, indent=1), "utf-8")

    # ---- 创建/控制（加锁，供后台线程并发） ----
    def follow_address(self, address: str, name: str, settings: CopySettings, live: bool = False, agree_risk: bool = False,
                       wallet: HLWallet | None = None, testnet: bool = True, start_ms: int | None = None) -> DexFollow:
        with self.lock:
            address = (address or "").strip()
            if not valid_address(address):
                raise ValueError(tr("跟单地址格式不正确（0x 开头 42 位）"))
            settings.validate()
            if live:
                if not agree_risk:
                    raise PermissionError(tr("真实跟单需先勾选风险协议"))
                if wallet is None:
                    raise ValueError(tr("真实跟单需先在“账户授权”添加 API 钱包并选择"))
                testnet = wallet.testnet
            if any(isinstance(f, DexFollow) and f.address.lower() == address.lower() and f.state == "running"
                   and f.live == live for f in self.follows):
                raise ValueError(tr("已在跟单该地址，请先停止或修改设置"))
            t = Trader("hl-" + address.lower(), name.strip() or short_addr(address), "Hyperliquid", "swap",
                       symbols=["BTC", "ETH", "SOL"], source="Hyperliquid")
            f = DexFollow(uuid.uuid4().hex[:8], t, settings, tr("真实") if live else tr("模拟"), address=address, live=live,
                          testnet=testnet, wallet_id=wallet.id if wallet else "",
                          start_ms=int(time.time() * 1000) if start_ms is None else start_ms)
            f.last_fill_ms = f.start_ms
            f.roll_day()
            f.log(tr('开始跟单 {v0}（{v1}，{v2}）', v0=t.name, v1=short_addr(address), v2='真实·' + ('测试网' if testnet else '主网') if live else '模拟'))
            self.follows.append(f); self.save()
            return f

    def stop(self, f, close_all: bool = False):
        with self.lock:
            super().stop(f, close_all)

    def resume(self, f):
        with self.lock:
            f.last_fill_ms = max(f.last_fill_ms, int(time.time() * 1000))        # 停止期间的成交不补跟
            super().resume(f)

    def remove(self, f):
        with self.lock:
            super().remove(f)

    # ---- 平仓按比例 ----
    def on_signal(self, f, ev: dict) -> str:
        if ev["action"] != "close" or ev.get("close_frac", 1.0) >= 0.999:
            return super().on_signal(f, ev)
        if f.state != "running":
            return "ignored"
        sym, px, frac = ev["symbol"], ev["price"], ev["close_frac"]
        f.last_price[sym] = px; f.last_event_ts = time.time()
        for p in f.positions:
            if p.symbol == sym and p.side == ev["side"]:
                q = p.qty * frac
                pnl = (px - p.entry) * q * (1 if p.side == "long" else -1)
                f.realized += pnl; f.fees += q * px * FEE
                p.qty -= q; p.notional *= (1 - frac)
                f.log(tr('跟随减仓 {v0} {v1:.0f}% @ {v2:,.4f}，盈亏 {v3:+,.2f}', v0=sym, v1=frac * 100, v2=px, v3=pnl))
                self.save()
                return "closed"
        return "ignored"

    # ---- 处理成交（真实模式经网关下单；失败回滚本地镜像） ----
    def process_fills(self, f: DexFollow, fills: list[dict], gateway=None, now_ms: int | None = None) -> list[str]:
        with self.lock:
            now_ms = int(time.time() * 1000) if now_ms is None else now_ms
            f.roll_day()
            if f.state != "running":
                return []
            evs = fills_to_events(fills, f.last_fill_ms, set(f.seen_tids))
            res = []
            for ev in evs:
                f.last_fill_ms = max(f.last_fill_ms, ev["time"]); f.seen_tids.extend(ev["tids"]); del f.seen_tids[:-300]
                before = list(f.positions); q_before = {id(p): p.qty for p in before}
                r = self.on_signal(f, ev)
                if r in ("opened", "closed"):
                    if f.live:
                        err = self._live_order(f, ev, r, before, q_before, gateway)
                        if err:
                            r = "failed:" + err
                    if not r.startswith("failed"):
                        f.today_trades += 1
                        f.latencies.append(max(0, now_ms - ev["time"])); del f.latencies[:-50]
                res.append(r)
            if evs:
                self.save()
            return res

    def _live_order(self, f: DexFollow, ev: dict, r: str, before: list, q_before: dict, gateway) -> str:
        """真实下单；失败则撤销本地镜像并记录。返回错误文本或空串。"""
        sym, side = ev["symbol"], ev["side"]
        try:
            if gateway is None:
                raise RuntimeError(tr("未配置下单网关"))
            if r == "opened":
                p = f.positions[-1]
                gateway.open(sym, side, p.qty)
                f.log(tr('链上开仓 {v0} {v1:.4f}', v0=sym, v1=p.qty))
            else:
                q = sum(q_before[id(p)] - (p.qty if p in f.positions else 0.0) for p in before
                        if p.symbol == sym and p.side == side)
                gateway.close(sym, side, q)
                f.log(tr('链上平仓 {v0} {v1:.4f}', v0=sym, v1=q))
            return ""
        except Exception as e:                               # noqa: BLE001
            msg = str(e)[:100]
            if r == "opened":
                p = f.positions.pop()
                f.fees -= p.notional * FEE; f.trades -= 1
            else:
                f.log(tr("⚠ 链上平仓失败，本地镜像已按信号平仓，请到 Hyperliquid 手动核对"))
            f.log(tr('下单失败：{v0}', v0=msg))
            return msg

    def on_price(self, f, prices):
        with self.lock:
            return super().on_price(f, prices)

    # ---- 汇总 ----
    def stats(self, live: bool | None = None) -> dict:
        fs = [f for f in self.follows if isinstance(f, DexFollow) and (live is None or f.live == live)]
        run = [f for f in fs if f.state == "running"]
        lat = [x for f in run for x in f.latencies[-20:]]
        return {"count": len(fs), "running": len(run), "stopped": len(fs) - len(run),
                "pnl": sum(f.pnl for f in fs), "realized": sum(f.realized for f in fs),
                "unrealized": sum(f.unrealized() for f in fs), "capital": sum(f.settings.max_position for f in run),
                "today_pnl": sum(f.today_pnl for f in fs), "today_trades": sum(f.today_trades for f in fs),
                "latency": sum(lat) / len(lat) if lat else None,
                "addresses": len({f.address.lower() for f in run})}

    def record_history(self):
        self.history.append(self.stats()["pnl"]); del self.history[:-120]
