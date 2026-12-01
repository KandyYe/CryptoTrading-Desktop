# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""F20h 跟单·CEX：带单员排行 + 跟单设置 + 本地镜像跟单（纸面）。

- 带单员数据：演示（确定性模拟）或 OKX 公开接口 /api/v5/copytrading/public-lead-traders（解析按官方字段实现：
  nickName、uniqueCode、pnlRatio、pnlRatios[{beginTs,pnlRatio}]、winRatio、aum、copyTraderNum、leadDays、traderInsts）。
  公开榜单不含“跟单者总收益/带单规模以外的明细”的字段按缺失显示“—”，不编造。
- 其余交易所没有可用的公开跟单接口时，用“公开数据 + 本地镜像下单”：由带单信号（演示为确定性信号）在本地按设置换算后纸面成交。
- 跟单设置：固定金额/按比例、单笔上限、止盈止损、最大持仓；风控超限只记录日志不下单。
- 所有收益只来自纸面/回放，不代表实盘；实盘网关尚未接入（拒绝）。
"""
from __future__ import annotations
from ...i18n import tr

import json
import time
import uuid
from dataclasses import dataclass, field, asdict
from pathlib import Path

DISCLAIMER = tr("带单员历史业绩不代表未来收益；跟单存在亏损风险，当前仅支持模拟/纸面")
FEE = 0.0005
PLATFORMS = ["OKX", "Binance", "Bybit", "Bitget"]
MARKETS = {"swap": tr("合约"), "spot": tr("现货")}
OKX_RANK_URL = "https://www.okx.com/api/v5/copytrading/public-lead-traders?instType=SWAP&limit=20"


@dataclass
class Trader:
    id: str
    name: str
    exchange: str
    market: str = "swap"
    ret7: float | None = None          # 7 天收益率（小数）
    win_rate: float | None = None
    lead_size: float | None = None     # 带单规模 USDT（AUM）
    followers_pnl: float | None = None  # 跟单者总收益 USDT
    followers: int | None = None
    curve: list[float] = field(default_factory=list)   # 收益曲线（累计收益率）
    symbols: list[str] = field(default_factory=list)
    source: str = tr("演示")


def _h(s: str) -> float:
    """确定性伪随机 0~1（md5，跨进程稳定）。"""
    import hashlib
    return int(hashlib.md5(s.encode("utf-8")).hexdigest()[:8], 16) / 0xFFFFFFFF


NAMES = [tr("稳健老K"), tr("BTC波段王"), tr("夜盘猎手"), tr("趋势跟随者"), tr("网格大师"), tr("ETH信仰"), tr("低回撤老张"), tr("SOL短线"),
         tr("套利小能手"), tr("均线派"), tr("突破先锋"), tr("资金管家")]


def demo_traders() -> list[Trader]:
    out = []
    for i, nm in enumerate(NAMES):
        for ex in PLATFORMS[: 2 + i % 3]:
            for mk in (("swap", "spot") if i % 3 == 0 else ("swap",)):
                key = f"{nm}{ex}{mk}"
                curve, v = [], 0.0
                for d in range(30):
                    v += (_h(f"{key}{d}") - 0.42) * 0.03
                    curve.append(v)
                ret7 = curve[-1] - curve[-8]
                out.append(Trader(f"demo-{ex}-{mk}-{i}", nm, ex, mk, ret7, 0.4 + _h(key + "w") * 0.35,
                                  20000 + _h(key + "a") * 900000, (_h(key + "p") - 0.3) * 80000,
                                  int(5 + _h(key + "f") * 200), curve,
                                  ["BTC-USDT", "ETH-USDT", "SOL-USDT"][: 1 + i % 3]))
    return out


def parse_okx_lead_traders(resp: dict) -> list[Trader]:
    """OKX public-lead-traders 响应 -> Trader 列表。7 天收益率由 pnlRatios 日序列推算（点数不足则为 None）。"""
    out = []
    for blk in resp.get("data") or []:
        for r in blk.get("ranks") or []:
            try:
                code = str(r["uniqueCode"]); name = str(r.get("nickName") or code)
            except KeyError:
                continue

            def num(k):
                try:
                    return float(r[k])
                except (KeyError, ValueError, TypeError):
                    return None
            pts = []
            for p in r.get("pnlRatios") or []:
                try:
                    pts.append((int(p["beginTs"]), float(p["pnlRatio"])))
                except (KeyError, ValueError, TypeError):
                    pass
            pts.sort()
            curve = [v for _, v in pts]
            ret7 = None
            if len(pts) >= 8 and 6.5 * 86400000 <= pts[-1][0] - pts[-8][0] <= 7.5 * 86400000:
                ret7 = (1 + curve[-1]) / (1 + curve[-8]) - 1
            out.append(Trader(f"okx-{code}", name, "OKX", "swap", ret7, num("winRatio"), num("aum"), None,
                              int(num("copyTraderNum") or 0) if num("copyTraderNum") is not None else None,
                              curve, [str(s) for s in (r.get("traderInsts") or [])][:6], tr("OKX 公开榜单")))
    return out


def fetch_okx(proxy: str = "", timeout: float = 8.0, fetch=None) -> list[Trader]:
    if fetch:
        data = fetch(OKX_RANK_URL)
    else:
        import urllib.request
        handlers = [urllib.request.ProxyHandler({"http": proxy, "https": proxy})] if proxy else []
        op = urllib.request.build_opener(*handlers)
        with op.open(urllib.request.Request(OKX_RANK_URL, headers={"User-Agent": "CryptoTrading"}), timeout=timeout) as r:
            data = json.loads(r.read().decode("utf-8"))
    if str(data.get("code", "0")) != "0":
        raise ConnectionError(tr('OKX 返回错误：{v0}', v0=data.get('msg')))
    ts = parse_okx_lead_traders(data)
    if not ts:
        raise ConnectionError(tr("OKX 榜单为空"))
    return ts


def filter_traders(ts: list[Trader], market: str = "", exchange: str = "", search: str = "",
                   favorites: set[str] | None = None, only_favorites: bool = False,
                   sort: str = "ret7") -> list[Trader]:
    res = []
    for t in ts:
        if market and t.market != market:
            continue
        if exchange and t.exchange != exchange:
            continue
        if search and search.strip().lower() not in t.name.lower():
            continue
        if only_favorites and (favorites is None or t.id not in favorites):
            continue
        res.append(t)
    key = {"ret7": lambda t: t.ret7, "win": lambda t: t.win_rate, "size": lambda t: t.lead_size,
           "pnl": lambda t: t.followers_pnl}[sort]
    return sorted(res, key=lambda t: (key(t) is None, -(key(t) or 0)))


# ------------------------------------------------------------------ 跟单设置与引擎
@dataclass
class CopySettings:
    mode: str = "fixed"               # fixed 固定金额 / ratio 按比例
    amount: float = 100.0             # fixed：每笔跟单金额 USDT
    ratio: float = 0.1                # ratio：带单员单笔金额 × ratio
    max_per_trade: float = 500.0      # 单笔上限 USDT
    tp: float = 0.0                   # 止盈 %（相对开仓价，0 = 不设）
    sl: float = 0.0                   # 止损 %
    max_position: float = 1000.0      # 最大持仓（所有未平仓名义金额之和）USDT
    leverage: float = 1.0

    def validate(self) -> "CopySettings":
        if self.mode not in ("fixed", "ratio"):
            raise ValueError(tr("跟单方式必须是固定金额或按比例"))
        if self.mode == "fixed" and self.amount <= 0:
            raise ValueError(tr("固定金额必须大于 0"))
        if self.mode == "ratio" and not (0 < self.ratio <= 10):
            raise ValueError(tr("比例需在 (0, 10] 之间"))
        if self.max_per_trade <= 0 or self.max_position <= 0:
            raise ValueError(tr("单笔上限与最大持仓必须大于 0"))
        if self.max_position < self.max_per_trade:
            raise ValueError(tr("最大持仓不能小于单笔上限"))
        if self.tp < 0 or self.sl < 0:
            raise ValueError(tr("止盈止损不能为负"))
        if not (1 <= self.leverage <= 125):
            raise ValueError(tr("杠杆需在 1~125 之间"))
        return self


@dataclass
class CopyPos:
    symbol: str
    side: str            # long / short
    qty: float
    entry: float
    notional: float
    ts: float = field(default_factory=time.time)
    trader_ref: str = ""


@dataclass
class Follow:
    id: str
    trader: Trader
    settings: CopySettings
    mode: str = tr("模拟")
    state: str = "running"                 # running / stopped
    realized: float = 0.0
    fees: float = 0.0
    positions: list[CopyPos] = field(default_factory=list)
    trades: int = 0
    skipped: int = 0
    logs: list[str] = field(default_factory=list)
    started: float = field(default_factory=time.time)
    last_event_ts: float = 0.0
    last_price: dict = field(default_factory=dict)

    @property
    def open_notional(self) -> float:
        return sum(p.notional for p in self.positions)

    def unrealized(self) -> float:
        u = 0.0
        for p in self.positions:
            px = self.last_price.get(p.symbol, p.entry)
            u += (px - p.entry) * p.qty * (1 if p.side == "long" else -1)
        return u

    @property
    def pnl(self) -> float:
        return self.realized + self.unrealized() - self.fees

    def log(self, msg: str):
        self.logs.append(time.strftime("%H:%M:%S ") + msg); del self.logs[:-200]


def demo_signal(trader: Trader, k: int, price_for) -> dict | None:
    """带单员第 k 个时刻的确定性信号：无持仓倾向开仓，有持仓倾向平仓。返回 None 或事件字典。
    事件含 action(open/close)、symbol、side、price、trader_notional。"""
    r = _h(f"{trader.id}:{k}")
    if r > 0.22:
        return None
    syms = trader.symbols or ["BTC-USDT"]
    sym = syms[int(_h(f"{trader.id}:s{k}") * len(syms)) % len(syms)]
    action = "open" if _h(f"{trader.id}:a{k}") < 0.55 else "close"
    side = "long" if trader.market == "spot" or _h(f"{trader.id}:d{k}") < 0.6 else "short"
    return {"action": action, "symbol": sym, "side": side, "price": price_for(sym, k),
            "trader_notional": 200 + _h(f"{trader.id}:n{k}") * 1800, "k": k}


class CopyEngine:
    def __init__(self, path: str | Path | None = None):
        if path is None:
            from ...config import config_dir
            path = Path(config_dir()) / "copytrade.json"
        self.path = Path(path)
        self.follows: list[Follow] = []
        self.favorites: set[str] = set()
        self._load()

    # ---- 持久化（仅收藏与跟单配置/持仓，不含任何密钥）----
    def _load(self):
        try:
            d = json.loads(self.path.read_text("utf-8"))
            self.favorites = set(d.get("favorites", []))
            for x in d.get("follows", []):
                t = Trader(**x["trader"]); s = CopySettings(**x["settings"])
                f = Follow(x["id"], t, s, x.get("mode", tr("模拟")), x.get("state", "running"), x.get("realized", 0.0),
                           x.get("fees", 0.0), [CopyPos(**p) for p in x.get("positions", [])], x.get("trades", 0),
                           x.get("skipped", 0), x.get("logs", []), x.get("started", time.time()))
                f.last_price = x.get("last_price", {})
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
                       "logs": f.logs[-50:], "started": f.started, "last_price": f.last_price})
        self.path.write_text(json.dumps({"favorites": sorted(self.favorites), "follows": fs}, ensure_ascii=False, indent=1), "utf-8")

    def toggle_favorite(self, t: Trader) -> bool:
        on = t.id not in self.favorites
        (self.favorites.add if on else self.favorites.discard)(t.id)
        self.save()
        return on

    # ---- 创建/控制 ----
    def follow(self, trader: Trader, settings: CopySettings, live: bool = False, agree_risk: bool = False) -> Follow:
        settings.validate()
        if live:
            if not agree_risk:
                raise PermissionError(tr("实盘需先勾选风险协议"))
            raise NotImplementedError(tr("实盘跟单网关尚未接入，仅支持模拟/纸面"))
        if any(f.trader.id == trader.id and f.state == "running" for f in self.follows):
            raise ValueError(tr("已在跟单该带单员，请先停止或修改设置"))
        f = Follow(uuid.uuid4().hex[:8], trader, settings)
        f.log(tr('开始跟单 {v0}（{v1}·{v2}，纸面）', v0=trader.name, v1=trader.exchange, v2=MARKETS[trader.market]))
        self.follows.append(f); self.save()
        return f

    def stop(self, f: Follow, close_all: bool = False):
        f.state = "stopped"
        if close_all:
            for p in list(f.positions):
                self._close(f, p, f.last_price.get(p.symbol, p.entry), tr("停止并平仓"))
        f.log(tr("已停止") + (tr("并平仓") if close_all else ""))
        self.save()

    def resume(self, f: Follow):
        f.state = "running"; f.log(tr("已继续")); self.save()

    def remove(self, f: Follow):
        if f.positions and f.state == "running":
            raise ValueError(tr("请先停止跟单"))
        self.follows.remove(f); self.save()

    # ---- 信号处理 ----
    def _size(self, s: CopySettings, trader_notional: float) -> float:
        n = s.amount if s.mode == "fixed" else trader_notional * s.ratio
        return min(n, s.max_per_trade)

    def on_signal(self, f: Follow, ev: dict) -> str:
        """处理一条带单信号，返回结果说明：opened / closed / skipped:原因 / ignored。"""
        if f.state != "running":
            return "ignored"
        px, sym = ev["price"], ev["symbol"]
        f.last_price[sym] = px
        f.last_event_ts = time.time()
        s = f.settings
        if ev["action"] == "open":
            notional = self._size(s, ev.get("trader_notional", s.amount))
            if f.open_notional + notional > s.max_position + 1e-9:
                f.skipped += 1; f.log(tr('跳过开仓 {v0}：超过最大持仓 {v1:,.0f} USDT', v0=sym, v1=s.max_position))
                return tr("skipped:超过最大持仓")
            if px <= 0 or notional <= 0:
                return tr("skipped:价格或金额无效")
            qty = notional * s.leverage / px
            fee = notional * s.leverage * FEE
            f.fees += fee
            f.positions.append(CopyPos(sym, ev["side"], qty, px, notional * s.leverage, trader_ref=str(ev.get("k", ""))))
            f.trades += 1
            f.log(tr('跟随开{v0} {v1} @ {v2:,.4f}，金额 {v3:,.2f}', v0='多' if ev['side'] == 'long' else '空', v1=sym, v2=px, v3=notional))
            self.save()
            return "opened"
        # close：平掉同币种同方向最早一笔
        for p in f.positions:
            if p.symbol == sym and p.side == ev["side"]:
                self._close(f, p, px, tr("跟随平仓")); self.save()
                return "closed"
        return "ignored"

    def _close(self, f: Follow, p: CopyPos, px: float, why: str):
        pnl = (px - p.entry) * p.qty * (1 if p.side == "long" else -1)
        f.realized += pnl
        f.fees += p.qty * px * FEE
        f.positions.remove(p)
        f.log(tr('{v0} {v1} @ {v2:,.4f}，盈亏 {v3:+,.2f}', v0=why, v1=p.symbol, v2=px, v3=pnl))

    def on_price(self, f: Follow, prices: dict[str, float]):
        """更新行情并检查止盈止损。"""
        if f.state != "running":
            return []
        f.last_price.update(prices)
        s, hits = f.settings, []
        for p in list(f.positions):
            px = prices.get(p.symbol)
            if px is None:
                continue
            ch = (px / p.entry - 1) * (1 if p.side == "long" else -1) * 100
            if s.sl and ch <= -s.sl:
                self._close(f, p, px, tr("止损")); hits.append((p.symbol, tr("止损")))
            elif s.tp and ch >= s.tp:
                self._close(f, p, px, tr("止盈")); hits.append((p.symbol, tr("止盈")))
        if hits:
            self.save()
        return hits
