# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""F20g 智能套利：资金费率 / 基差 / 价差机会计算 + 双腿同时下单（一腿失败自动回滚）+ 自动平仓 + 我的套利。

套利类型：
- auto 自动赚币：正向/反向/跨所永续 中每个币种年化最高且 7 日同向的机会
- forward 正向：买现货 + 空永续（费率为正时收费率）
- reverse 反向：卖（借）现货 + 多永续（费率为负时收费率；未计借币利息）
- cross_perp 跨所永续：A 所空永续 + B 所多永续，收两所费率差
- perp_future 永续-期货：永续与交割合约基差收敛，叠加永续资金费
- spot_future 价差-期现：买现货 + 空交割合约，收基差
- future_future 价差-期期：近远月价差

所有收益为理论计算（不含手续费），仅供参考；运行仅限纸面撮合，实盘网关尚未接入（拒绝）。
数据源：演示（确定性模拟）或公开接口（默认 OKX + Bybit；Binance 仅用户手动选择时请求；失败则保持演示数据并提示）。
"""
from __future__ import annotations
from ...i18n import tr

import json
import math
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, asdict
from pathlib import Path

DISCLAIMER = tr("收益为理论计算（不含手续费），仅供参考")
EXCHANGES = ["OKX", "Binance", "Bybit", "Bitget"]
KINDS = {"auto": tr("自动赚币"), "forward": tr("正向"), "reverse": tr("反向"), "cross_perp": tr("跨所永续"),
         "perp_future": tr("永续-期货"), "spot_future": tr("价差-期现"), "future_future": tr("价差-期期")}
FUNDING_KINDS = {"forward", "reverse", "cross_perp", "perp_future"}
FEE = {"spot": 0.001, "perp": 0.0005, "future": 0.0005}
MARKET_NAMES = {"spot": tr("现货"), "perp": tr("永续"), "future": tr("交割")}


# ------------------------------------------------------------------ 数据模型
@dataclass
class Snap:
    """某交易所某币种的行情快照。funding 为单个结算周期费率（如 0.0001 = 0.01%）。"""
    exchange: str
    coin: str
    spot: float = 0.0
    perp: float = 0.0
    funding: float = 0.0
    predicted: float | None = None
    interval_h: float = 8.0
    next_ts: float = 0.0                       # 下次结算时间（unix 秒）
    hist: list[float] = field(default_factory=list)       # 近 7 日每期费率（最多 21 个）
    futures: list[tuple[str, float, float]] = field(default_factory=list)   # (合约名, 剩余天数, 价格)
    basis_hist: dict = field(default_factory=dict)        # {合约名: 近 7 日年化基差列表}（可选）
    volume: float | None = None                # 24h 成交额 USDT（可选）


@dataclass
class Leg:
    exchange: str
    market: str            # spot / perp / future
    inst: str              # 展示用合约名
    price: float
    side: str              # buy / sell

    def label(self) -> str:
        return f"{self.exchange} {MARKET_NAMES[self.market]}"


@dataclass
class Opportunity:
    key: str
    kind: str
    coin: str
    long_leg: Leg
    short_leg: Leg
    annual: float                         # 当前年化（小数）
    funding_now: float | None             # 费率（展示用，单期）
    funding_pred: float | None
    spread: float                         # 价差率（空腿相对多腿）
    capacity: float | None                # 持仓价值/容量 USDT
    payback_days: float | None
    annual7: float | None
    trend: list[float]
    next_ts: float
    sub_kind: str = ""                    # auto 时记录底层类型

    @property
    def combo(self) -> str:
        """↑ = 做多腿，↓ = 做空腿。"""
        return f"{self.long_leg.label()}↑ / {self.short_leg.label()}↓"

    @property
    def contract_types(self) -> set[str]:
        return {l.market for l in (self.long_leg, self.short_leg)} & {"perp", "future"}

    @property
    def exchanges(self) -> set[str]:
        return {self.long_leg.exchange, self.short_leg.exchange}


def per_day(interval_h: float) -> float:
    return 24.0 / max(1.0, interval_h)


def _open_cost(a: str, b: str) -> float:
    return FEE[a] + FEE[b]


def _payback(annual: float, a: str, b: str) -> float | None:
    if annual <= 0:
        return None
    return _open_cost(a, b) / (annual / 365.0)


def _avg(xs):
    return sum(xs) / len(xs) if xs else None


def _mk(kind, coin, long_leg, short_leg, annual, f_now, f_pred, spread, cap, payback, a7, trend, nxt, sub=""):
    key = f"{kind}:{coin}:{long_leg.exchange}-{long_leg.market}-{long_leg.inst}:{short_leg.exchange}-{short_leg.market}-{short_leg.inst}"
    return Opportunity(key, kind, coin, long_leg, short_leg, annual, f_now, f_pred, spread, cap, payback, a7, trend, nxt, sub)


def _cap(*snaps: Snap) -> float | None:
    vols = [s.volume for s in snaps if s.volume]
    return min(vols) * 0.005 if vols else None


def build_opportunities(snaps: dict[tuple[str, str], Snap]) -> list[Opportunity]:
    """由快照生成全部机会（不含 auto）。仅保留数据完整、价格有效的组合。"""
    out: list[Opportunity] = []
    by_coin: dict[str, list[Snap]] = {}
    for s in snaps.values():
        by_coin.setdefault(s.coin, []).append(s)
    for coin, ss in by_coin.items():
        ss = sorted(ss, key=lambda s: s.exchange)
        for s in ss:
            pd_ = per_day(s.interval_h)
            # 正向 / 反向：现货 + 永续
            if s.spot > 0 and s.perp > 0:
                f, pf = s.funding, s.predicted
                spr = (s.perp - s.spot) / s.spot
                tr = list(s.hist)
                a7f = _avg(tr)
                out.append(_mk("forward", coin, Leg(s.exchange, "spot", f"{coin}-USDT", s.spot, "buy"),
                               Leg(s.exchange, "perp", f"{coin}-USDT-SWAP", s.perp, "sell"),
                               f * pd_ * 365, f, pf, spr, _cap(s), _payback(f * pd_ * 365, "spot", "perp"),
                               a7f * pd_ * 365 if a7f is not None else None, tr, s.next_ts))
                out.append(_mk("reverse", coin, Leg(s.exchange, "perp", f"{coin}-USDT-SWAP", s.perp, "buy"),
                               Leg(s.exchange, "spot", f"{coin}-USDT", s.spot, "sell"),
                               -f * pd_ * 365, f, pf, (s.spot - s.perp) / s.perp, _cap(s),
                               _payback(-f * pd_ * 365, "spot", "perp"),
                               -a7f * pd_ * 365 if a7f is not None else None, [-x for x in tr], s.next_ts))
            # 期货相关
            for name, days, px in s.futures:
                if px <= 0 or days <= 0:
                    continue
                if s.spot > 0:
                    basis = (px - s.spot) / s.spot
                    ann = basis * 365 / days
                    h = s.basis_hist.get(name)
                    out.append(_mk("spot_future", coin, Leg(s.exchange, "spot", f"{coin}-USDT", s.spot, "buy"),
                                   Leg(s.exchange, "future", name, px, "sell"), ann, None, None, basis, _cap(s),
                                   _payback(ann, "spot", "future"), _avg(h) if h else None, list(h or []), s.next_ts))
                if s.perp > 0:
                    basis = (px - s.perp) / s.perp
                    ann_b = basis * 365 / days
                    fund_ann = s.funding * pd_ * 365
                    a7h = _avg(s.hist)
                    # 多永续 + 空期货：收基差，付资金费
                    opt_a = ann_b - fund_ann
                    opt_b = -ann_b + fund_ann         # 空永续 + 多期货
                    if opt_a >= opt_b:
                        ll, sl, ann, spr = (Leg(s.exchange, "perp", f"{coin}-USDT-SWAP", s.perp, "buy"),
                                            Leg(s.exchange, "future", name, px, "sell"), opt_a, basis)
                    else:
                        ll, sl, ann, spr = (Leg(s.exchange, "future", name, px, "buy"),
                                            Leg(s.exchange, "perp", f"{coin}-USDT-SWAP", s.perp, "sell"), opt_b, -basis)
                    if a7h is None:
                        a7 = None
                    else:
                        a7 = (ann_b - a7h * pd_ * 365) if opt_a >= opt_b else -(ann_b - a7h * pd_ * 365)
                    out.append(_mk("perp_future", coin, ll, sl, ann, s.funding, s.predicted, spr, _cap(s),
                                   _payback(ann, "perp", "future"), a7,
                                   list(s.hist) if opt_a >= opt_b else [-x for x in s.hist], s.next_ts))
            fs = sorted([f for f in s.futures if f[2] > 0 and f[1] > 0], key=lambda x: x[1])
            for i in range(len(fs) - 1):
                (n1, d1, p1), (n2, d2, p2) = fs[i], fs[i + 1]
                if d2 <= d1:
                    continue
                spr = (p2 - p1) / p1
                ann = spr * 365 / (d2 - d1)
                if ann >= 0:
                    ll, sl = Leg(s.exchange, "future", n1, p1, "buy"), Leg(s.exchange, "future", n2, p2, "sell")
                else:
                    ll, sl, ann, spr = Leg(s.exchange, "future", n2, p2, "buy"), Leg(s.exchange, "future", n1, p1, "sell"), -ann, -spr
                out.append(_mk("future_future", coin, ll, sl, ann, None, None, spr, _cap(s), _payback(ann, "future", "future"),
                               None, [], s.next_ts))
        # 跨所永续
        ps = [s for s in ss if s.perp > 0]
        for i in range(len(ps)):
            for j in range(i + 1, len(ps)):
                a, b = ps[i], ps[j]
                da, db = a.funding * per_day(a.interval_h) * 365, b.funding * per_day(b.interval_h) * 365
                s_leg, l_leg, sa, sb = (a, b, a, b) if da >= db else (b, a, b, a)   # 空费率高的，多费率低的
                ann = (s_leg.funding * per_day(s_leg.interval_h) - l_leg.funding * per_day(l_leg.interval_h)) * 365
                n = min(len(s_leg.hist), len(l_leg.hist))
                tr = [x - y for x, y in zip(s_leg.hist[-n:], l_leg.hist[-n:])] if n else []
                a7 = _avg(tr) * per_day(s_leg.interval_h) * 365 if tr else None
                out.append(_mk("cross_perp", coin, Leg(l_leg.exchange, "perp", f"{coin}-USDT-SWAP", l_leg.perp, "buy"),
                               Leg(s_leg.exchange, "perp", f"{coin}-USDT-SWAP", s_leg.perp, "sell"), ann,
                               s_leg.funding - l_leg.funding,
                               (s_leg.predicted - l_leg.predicted) if s_leg.predicted is not None and l_leg.predicted is not None else None,
                               (s_leg.perp - l_leg.perp) / l_leg.perp, _cap(s_leg, l_leg),
                               _payback(ann, "perp", "perp"), a7, tr, min(s_leg.next_ts, l_leg.next_ts)))
    return out


def auto_earn(opps: list[Opportunity]) -> list[Opportunity]:
    """自动赚币：每个币种在 正向/反向/跨所永续 中取年化最高、且 7 日年化同为正（有数据时）的一条。"""
    best: dict[str, Opportunity] = {}
    for o in opps:
        if o.kind not in ("forward", "reverse", "cross_perp") or o.annual <= 0:
            continue
        if o.annual7 is not None and o.annual7 <= 0:
            continue
        if o.coin not in best or o.annual > best[o.coin].annual:
            best[o.coin] = o
    res = []
    for o in best.values():
        c = Opportunity(**{**asdict_shallow(o), "kind": "auto", "sub_kind": o.kind})
        res.append(c)
    return sorted(res, key=lambda x: -x.annual)


def asdict_shallow(o: Opportunity) -> dict:
    return {f: getattr(o, f) for f in o.__dataclass_fields__}


def filter_opps(opps: list[Opportunity], kind: str = "", search: str = "", exchange: str = "", contract: str = "",
                favorites: set[str] | None = None, only_favorites: bool = False) -> list[Opportunity]:
    """kind 为空 = 全部；auto 走 auto_earn；contract 为 perp / future / ""。按当前年化降序。"""
    base = auto_earn(opps) if kind == "auto" else [o for o in opps if not kind or o.kind == kind]
    res = []
    for o in base:
        if search and search.strip().upper() not in o.coin.upper():
            continue
        if exchange and exchange not in o.exchanges:
            continue
        if contract and contract not in o.contract_types:
            continue
        if only_favorites and (favorites is None or o.key not in favorites and _fav_key(o) not in favorites):
            continue
        res.append(o)
    return sorted(res, key=lambda o: -o.annual)


def _fav_key(o: Opportunity) -> str:
    """收藏键与类型无关（auto 的底层键沿用原类型）。"""
    return o.key if o.kind != "auto" else o.key.replace("auto:", f"{o.sub_kind}:", 1)


# ------------------------------------------------------------------ 数据源
COINS = {"BTC": 64000.0, "ETH": 3100.0, "SOL": 150.0, "XRP": 0.55, "DOGE": 0.14, "BNB": 580.0, "ADA": 0.42,
         "AVAX": 28.0, "LINK": 14.0, "LTC": 70.0, "SUI": 1.6, "TON": 5.5}


def _h(s: str) -> float:
    """确定性伪随机 0~1（不依赖 hash 随机种子）。"""
    x = 0
    for ch in s:
        x = (x * 131 + ord(ch)) % 1000003
    return (x % 10007) / 10007.0


class DemoProvider:
    """确定性演示数据；t 递增使费率与价差缓慢漂移（用于演示自动平仓）。"""
    name = tr("演示数据")

    def __init__(self, now: float | None = None):
        self.t = 0
        self.now = now

    def snapshot(self) -> dict[tuple[str, str], Snap]:
        now = self.now if self.now is not None else time.time()
        out = {}
        for ci, (coin, base) in enumerate(COINS.items()):
            for ei, ex in enumerate(EXCHANGES):
                r = _h(f"{coin}{ex}")
                drift = math.sin((self.t + ci * 3 + ei * 5) / 9.0)
                f = (r - 0.4) * 0.0004 + drift * 0.00004            # 约 -0.02% ~ 0.03%
                spot = base * (1 + (_h(f"s{coin}{ex}") - 0.5) * 0.0008)
                perp = spot * (1 + f * 2.5 + (_h(f"p{coin}{ex}") - 0.5) * 0.0006)
                hist = [f + (_h(f"h{coin}{ex}{i}") - 0.5) * 0.0001 for i in range(21)]
                interval = 4.0 if (ci + ei) % 5 == 0 else 8.0
                nxt = (int(now // (interval * 3600)) + 1) * interval * 3600
                futs = []
                for name, days in ((tr("当季"), 40.0), (tr("次季"), 130.0)):
                    ann = 0.03 + _h(f"b{coin}{ex}{name}") * 0.09 + drift * 0.005
                    futs.append((f"{coin}-USDT-{name}", days, spot * (1 + ann * days / 365)))
                bh = {n: [0.04 + (_h(f"bh{coin}{n}{i}") - 0.5) * 0.03 for i in range(7)] for n, _, _ in futs}
                out[(ex, coin)] = Snap(ex, coin, spot, perp, f, f + drift * 0.00005, interval, nxt, hist, futs, bh,
                                       base * 1e7 * (0.4 + _h(f"v{coin}{ex}")))
        return out


def parse_binance_premium(rows: list[dict], now: float | None = None) -> dict[tuple[str, str], Snap]:
    """Binance /fapi/v1/premiumIndex：symbol、markPrice、indexPrice（≈现货）、lastFundingRate、nextFundingTime(ms)。"""
    out = {}
    for r in rows:
        sym = str(r.get("symbol", ""))
        if not sym.endswith("USDT") or "_" in sym:
            continue
        try:
            mark, idx = float(r["markPrice"]), float(r["indexPrice"])
            f, nxt = float(r["lastFundingRate"]), float(r["nextFundingTime"]) / 1000.0
        except (KeyError, ValueError, TypeError):
            continue
        coin = sym[:-4]
        if mark > 0 and idx > 0:
            out[("Binance", coin)] = Snap("Binance", coin, idx, mark, f, None, 8.0, nxt)
    return out


def parse_bybit_tickers(resp: dict) -> dict[tuple[str, str], Snap]:
    """Bybit v5 /v5/market/tickers?category=linear：symbol、markPrice、indexPrice、fundingRate、nextFundingTime(ms)、turnover24h。"""
    out = {}
    for r in (resp.get("result") or {}).get("list", []):
        sym = str(r.get("symbol", ""))
        if not sym.endswith("USDT") or "-" in sym:
            continue
        try:
            mark, idx = float(r["markPrice"]), float(r["indexPrice"])
            f, nxt = float(r["fundingRate"]), float(r["nextFundingTime"]) / 1000.0
            vol = float(r.get("turnover24h") or 0) or None
        except (KeyError, ValueError, TypeError):
            continue
        coin = sym[:-4]
        if mark > 0 and idx > 0:
            out[("Bybit", coin)] = Snap("Bybit", coin, idx, mark, f, None, 8.0, nxt, volume=vol)
    return out


def parse_okx(funding: dict, marks: dict, spots: dict) -> dict[tuple[str, str], Snap]:
    """OKX 公开接口：public/funding-rate?instId=ANY（费率/下次结算）、public/mark-price?instType=SWAP（标记价）、
    market/tickers?instType=SPOT（现货价与 24h 成交额 volCcy24h≈USDT）。只取 *-USDT-SWAP 与 *-USDT 现货。"""
    mk = {r.get("instId"): r for r in (marks or {}).get("data", [])}
    sp = {r.get("instId"): r for r in (spots or {}).get("data", [])}
    out = {}
    for r in (funding or {}).get("data", []):
        inst = str(r.get("instId", ""))
        if not inst.endswith("-USDT-SWAP"):
            continue
        coin = inst[:-len("-USDT-SWAP")]
        try:
            f = float(r["fundingRate"])
            nxt = float(r.get("fundingTime") or r.get("nextFundingTime")) / 1000.0
            mark = float(mk[inst]["markPx"])
            spot = float(sp[f"{coin}-USDT"]["last"])
        except (KeyError, ValueError, TypeError):
            continue
        interval = 8.0
        try:
            interval = (float(r["nextFundingTime"]) - float(r["fundingTime"])) / 3.6e6 or 8.0
        except (KeyError, ValueError, TypeError):
            pass
        try:
            pred = float(r["nextFundingRate"]) if r.get("nextFundingRate") not in (None, "") else None
        except ValueError:
            pred = None
        try:
            vol = float(sp[f"{coin}-USDT"].get("volCcy24h") or 0) or None
        except ValueError:
            vol = None
        if mark > 0 and spot > 0:
            out[("OKX", coin)] = Snap("OKX", coin, spot, mark, f, pred, interval, nxt, volume=vol)
    return out


class LiveProvider:
    """公开接口数据源（无需 Key）。默认 OKX（主源）+ Bybit；Binance 仅在用户手动选择该平台时才请求。
    费率历史/交割合约暂不提供，对应列显示“—/暂无”。"""
    OKX = ("https://www.okx.com/api/v5/public/funding-rate?instId=ANY",
           "https://www.okx.com/api/v5/public/mark-price?instType=SWAP",
           "https://www.okx.com/api/v5/market/tickers?instType=SPOT")
    BINANCE = "https://fapi.binance.com/fapi/v1/premiumIndex"
    BYBIT = "https://api.bybit.com/v5/market/tickers?category=linear"
    DEFAULT_EXCHANGES = ("OKX", "Bybit")

    def __init__(self, proxy: str = "", timeout: float = 8.0, fetch=None, exchanges=None):
        self.proxy, self.timeout, self._fetch = proxy, timeout, fetch
        self.exchanges = list(exchanges or self.DEFAULT_EXCHANGES)

    @property
    def name(self) -> str:
        return tr('实时（{v0} 公开接口）', v0='/'.join(self.exchanges))

    def enable(self, exchange: str) -> bool:
        """用户手动选择某平台时才加入数据源；返回是否有变化。"""
        if exchange in ("OKX", "Binance", "Bybit") and exchange not in self.exchanges:
            self.exchanges.append(exchange)
            return True
        return False

    def _get(self, url: str):
        if self._fetch:
            return self._fetch(url)
        import urllib.request
        handlers = [urllib.request.ProxyHandler({"http": self.proxy, "https": self.proxy})] if self.proxy else []
        op = urllib.request.build_opener(*handlers)
        with op.open(urllib.request.Request(url, headers={"User-Agent": "CryptoTrading"}), timeout=self.timeout) as r:
            return json.loads(r.read().decode("utf-8"))

    def snapshot(self) -> dict[tuple[str, str], Snap]:
        out: dict = {}
        errs = []
        jobs = []
        if "OKX" in self.exchanges:
            jobs.append(("www.okx.com", lambda: parse_okx(*(self._get(u) for u in self.OKX))))
        if "Bybit" in self.exchanges:
            jobs.append(("api.bybit.com", lambda: parse_bybit_tickers(self._get(self.BYBIT))))
        if "Binance" in self.exchanges:
            jobs.append(("fapi.binance.com", lambda: parse_binance_premium(self._get(self.BINANCE))))
        for host, run in jobs:
            try:
                out.update(run())
            except Exception as e:                       # 网络/解析失败：记录，其余所继续
                errs.append(f"{host}: {type(e).__name__}")
        if not out:
            raise ConnectionError(tr("公开接口不可用（") + "；".join(errs) + "）")
        return out


# ------------------------------------------------------------------ 下单（纸面）与回滚
class LegFailed(Exception):
    pass


class PaperGateway:
    """纸面撮合：按给定价格 + 滑点成交，扣手续费。fail 集合用于测试注入失败（按 '交易所-市场-方向' 键）。"""

    def __init__(self, slippage: float = 0.0002):
        self.slip = slippage
        self.fail: set[str] = set()
        self.fail_rollback = False
        self.orders: list[dict] = []
        self._lock = threading.Lock()

    def place(self, leg: Leg, side: str, qty: float, price: float, reduce: bool = False) -> dict:
        key = f"{leg.exchange}-{leg.market}-{side}"
        if key in self.fail and not reduce:
            raise LegFailed(tr('{v0} {v1} 下单失败（模拟）', v0=leg.label(), v1=side))
        if reduce and self.fail_rollback:
            raise LegFailed(tr('{v0} 回滚失败（模拟）', v0=leg.label()))
        px = price * (1 + self.slip if side == "buy" else 1 - self.slip)
        fee = px * qty * FEE[leg.market]
        o = {"id": uuid.uuid4().hex[:10], "exchange": leg.exchange, "market": leg.market, "side": side, "qty": qty,
             "price": px, "fee": fee, "reduce": reduce}
        with self._lock:
            self.orders.append(o)
        return o


class LiveGateway:
    def place(self, *a, **k):
        raise NotImplementedError(tr("实盘网关尚未接入，仅支持模拟/纸面"))


@dataclass
class ArbPosition:
    id: str
    kind: str
    coin: str
    long_leg: Leg
    short_leg: Leg
    qty_long: float
    qty_short: float
    entry_long: float
    entry_short: float
    notional: float
    open_spread: float
    fees: float
    funding: float = 0.0
    state: str = "open"                      # open / closed / error
    opened: float = field(default_factory=time.time)
    closed: float = 0.0
    exit_long: float = 0.0
    exit_short: float = 0.0
    reason: str = ""
    note: str = ""
    sub_kind: str = ""

    @property
    def title(self) -> str:
        return f"{self.coin} {KINDS[self.kind]}"

    def pnl(self, px_long: float | None = None, px_short: float | None = None) -> float:
        if self.state == "closed":
            px_long, px_short = self.exit_long, self.exit_short
        px_long = self.entry_long if px_long is None else px_long
        px_short = self.entry_short if px_short is None else px_short
        return (px_long - self.entry_long) * self.qty_long + (self.entry_short - px_short) * self.qty_short + self.funding - self.fees

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "ArbPosition":
        d = dict(d); d["long_leg"] = Leg(**d["long_leg"]); d["short_leg"] = Leg(**d["short_leg"])
        return cls(**d)


@dataclass
class ArbConfig:
    stop_on_negative: bool = True            # 费率转负（收益转负）自动平仓
    stop_on_converge: bool = True            # 价差收敛自动平仓
    converge: float = 0.0002                 # 价差率 ≤ 该值视为收敛（0.02%）
    max_notional: float = 100000.0           # 单笔总资金上限


def leg_price(snaps: dict, leg: Leg, coin: str) -> float | None:
    s = snaps.get((leg.exchange, coin))
    if not s:
        return None
    if leg.market == "spot":
        return s.spot or None
    if leg.market == "perp":
        return s.perp or None
    for name, _, px in s.futures:
        if name == leg.inst:
            return px
    return None


def current_annual(pos: ArbPosition, snaps: dict) -> float | None:
    """持仓当前的理论年化（与建仓时同口径）；缺数据返回 None。"""
    opps = [o for o in build_opportunities({k: v for k, v in snaps.items() if k[1] == pos.coin})
            if o.kind == (pos.sub_kind or pos.kind)
            and o.long_leg.exchange == pos.long_leg.exchange and o.long_leg.market == pos.long_leg.market
            and o.long_leg.inst == pos.long_leg.inst and o.short_leg.exchange == pos.short_leg.exchange
            and o.short_leg.market == pos.short_leg.market and o.short_leg.inst == pos.short_leg.inst]
    return opps[0].annual if opps else None


class ArbManager:
    def __init__(self, path: str | Path | None = None, gateway=None, cfg: ArbConfig | None = None):
        if path is None:
            from ...config import config_dir
            path = Path(config_dir()) / "arbitrage.json"
        self.path = Path(path)
        self.gw = gateway or PaperGateway()
        self.cfg = cfg or ArbConfig()
        self.positions: list[ArbPosition] = []
        self.favorites: set[str] = set()
        self.logs: list[str] = []
        self._load()

    # ---- 持久化 ----
    def _load(self):
        try:
            d = json.loads(self.path.read_text("utf-8"))
            self.positions = [ArbPosition.from_dict(x) for x in d.get("positions", [])]
            self.favorites = set(d.get("favorites", []))
        except (OSError, ValueError, KeyError, TypeError):
            self.positions, self.favorites = [], set()

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps({"positions": [p.to_dict() for p in self.positions],
                                         "favorites": sorted(self.favorites)}, ensure_ascii=False, indent=1), "utf-8")

    def log(self, msg: str):
        self.logs.append(time.strftime("%H:%M:%S ") + msg); del self.logs[:-200]

    def toggle_favorite(self, o: Opportunity) -> bool:
        k = _fav_key(o)
        if k in self.favorites:
            self.favorites.discard(k); on = False
        else:
            self.favorites.add(k); on = True
        self.save()
        return on

    def is_favorite(self, o: Opportunity) -> bool:
        return _fav_key(o) in self.favorites

    # ---- 开仓：双腿同时下单，一腿失败回滚 ----
    def open(self, o: Opportunity, notional: float, live: bool = False, agree_risk: bool = False) -> ArbPosition:
        if notional <= 0:
            raise ValueError(tr("投入金额必须大于 0"))
        if notional > self.cfg.max_notional:
            raise ValueError(tr('超过单笔上限 {v0:,.0f} USDT', v0=self.cfg.max_notional))
        if live:
            if not agree_risk:
                raise PermissionError(tr("实盘需先勾选风险协议"))
            raise NotImplementedError(tr("实盘网关尚未接入，仅支持模拟/纸面"))
        ll, sl = o.long_leg, o.short_leg
        if ll.price <= 0 or sl.price <= 0:
            raise ValueError(tr("价格无效"))
        half = notional / 2
        q_long, q_short = half / ll.price, half / sl.price
        if ll.market == sl.market == "spot":
            raise ValueError(tr("两腿不能同为现货"))

        results: dict[str, dict | Exception] = {}

        def run(name, leg, side, qty, px):
            try:
                results[name] = self.gw.place(leg, side, qty, px)
            except Exception as e:                      # noqa: BLE001 记录后统一处理
                results[name] = e

        with ThreadPoolExecutor(max_workers=2) as ex:
            f1 = ex.submit(run, "long", ll, "buy", q_long, ll.price)
            f2 = ex.submit(run, "short", sl, "sell", q_short, sl.price)
            f1.result(); f2.result()
        ok = {k: v for k, v in results.items() if isinstance(v, dict)}
        bad = {k: v for k, v in results.items() if isinstance(v, Exception)}
        if bad:
            msg = "；".join(str(e) for e in bad.values())
            for k, fill in ok.items():              # 回滚已成交的那一腿
                leg, side = (ll, "sell") if k == "long" else (sl, "buy")
                try:
                    self.gw.place(leg, side, fill["qty"], fill["price"], reduce=True)
                    self.log(tr('{v0} 一腿失败，已回滚 {v1}：{v2}', v0=o.coin, v1=leg.label(), v2=msg))
                except Exception as e2:             # noqa: BLE001
                    pos = ArbPosition(uuid.uuid4().hex[:8], o.kind, o.coin, ll, sl, q_long, q_short, ll.price, sl.price,
                                      notional, o.spread, fill["fee"], state="error", sub_kind=o.sub_kind,
                                      note=tr('回滚失败，请手动处理 {v0}：{v1}', v0=leg.label(), v1=e2))
                    self.positions.append(pos); self.save()
                    self.log(tr('{v0} 回滚失败，需人工处理：{v1}', v0=o.coin, v1=e2))
                    raise LegFailed(tr('一腿失败且回滚失败，需手动平掉 {v0}：{v1}', v0=leg.label(), v1=e2)) from e2
            raise LegFailed(tr('一腿下单失败，已自动回滚：{v0}', v0=msg))
        pos = ArbPosition(uuid.uuid4().hex[:8], o.kind, o.coin, ll, sl, results["long"]["qty"], results["short"]["qty"],
                          results["long"]["price"], results["short"]["price"], notional, o.spread,
                          results["long"]["fee"] + results["short"]["fee"], sub_kind=o.sub_kind)
        self.positions.append(pos); self.save()
        self.log(tr('{v0} {v1} 已开仓 {v2:,.2f} USDT（纸面）', v0=o.coin, v1=KINDS[o.kind], v2=notional))
        return pos

    # ---- 平仓 ----
    def close(self, pos: ArbPosition, snaps: dict | None = None, reason: str = tr("手动平仓")) -> ArbPosition:
        if pos.state != "open":
            raise ValueError(tr("该持仓不是持仓中状态"))
        pl = (leg_price(snaps, pos.long_leg, pos.coin) if snaps else None) or pos.long_leg.price
        ps = (leg_price(snaps, pos.short_leg, pos.coin) if snaps else None) or pos.short_leg.price
        done = {}
        for name, leg, side, qty, px in (("long", pos.long_leg, "sell", pos.qty_long, pl),
                                         ("short", pos.short_leg, "buy", pos.qty_short, ps)):
            try:
                done[name] = self.gw.place(leg, side, qty, px, reduce=True)
            except Exception as e:                      # noqa: BLE001
                for k, fill in done.items():            # 平仓一腿失败：把已平的那腿重新建回，保持对冲
                    leg2, side2 = (pos.long_leg, "buy") if k == "long" else (pos.short_leg, "sell")
                    try:
                        self.gw.place(leg2, side2, fill["qty"], fill["price"])
                    except Exception:                   # noqa: BLE001
                        pos.state, pos.note = "error", tr('平仓失败且无法恢复对冲，请手动处理：{v0}', v0=e)
                        self.save()
                        raise LegFailed(pos.note) from e
                raise LegFailed(tr('平仓失败，持仓保持不变：{v0}', v0=e)) from e
        pos.exit_long, pos.exit_short = done["long"]["price"], done["short"]["price"]
        pos.fees += done["long"]["fee"] + done["short"]["fee"]
        pos.state, pos.closed, pos.reason = "closed", time.time(), reason
        self.save()
        self.log(tr('{v0} {v1} 已平仓（{v2}），盈亏 {v3:+,.2f}', v0=pos.coin, v1=KINDS[pos.kind], v2=reason, v3=pos.pnl()))
        return pos

    # ---- 资金费累计与自动平仓 ----
    def accrue(self, snaps: dict, hours: float) -> None:
        """按当前费率给持仓累计 hours 小时的资金费（多头付、空头收；永续腿才有）。"""
        for p in self.positions:
            if p.state != "open":
                continue
            for leg, qty, sign in ((p.long_leg, p.qty_long, -1), (p.short_leg, p.qty_short, 1)):
                if leg.market != "perp":
                    continue
                s = snaps.get((leg.exchange, p.coin))
                if s:
                    p.funding += sign * s.funding * s.perp * qty * hours / s.interval_h
        self.save()

    def check(self, snaps: dict) -> list[tuple[ArbPosition, str]]:
        """检查自动平仓条件并执行，返回 [(持仓, 原因)]。"""
        closed = []
        for p in list(self.positions):
            if p.state != "open":
                continue
            reason = ""
            kind = p.sub_kind or p.kind
            if self.cfg.stop_on_negative and kind in FUNDING_KINDS:
                a = current_annual(p, snaps)
                if a is not None and a < 0:
                    reason = tr("费率转负")
            if not reason and self.cfg.stop_on_converge and kind in ("cross_perp", "perp_future", "spot_future", "future_future"):
                pl, ps = leg_price(snaps, p.long_leg, p.coin), leg_price(snaps, p.short_leg, p.coin)
                if pl and ps and p.open_spread > self.cfg.converge and (ps - pl) / pl <= self.cfg.converge:
                    reason = tr("价差收敛")
            if reason:
                try:
                    self.close(p, snaps, reason); closed.append((p, reason))
                except LegFailed as e:
                    self.log(tr('{v0} 自动平仓失败：{v1}', v0=p.coin, v1=e))
        return closed

    def mark(self, p: ArbPosition, snaps: dict) -> float:
        pl, ps = leg_price(snaps, p.long_leg, p.coin), leg_price(snaps, p.short_leg, p.coin)
        return p.pnl(pl, ps)

    def remove(self, p: ArbPosition) -> None:
        if p.state == "open":
            raise ValueError(tr("请先平仓"))
        self.positions.remove(p); self.save()
