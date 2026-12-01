# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""选币筛选引擎（F22c）。

条件 DSL：Condition(field, op, value, period, n, weight)；方案 Scheme(条件列表 + 与/或 + 交易所/市场/计价币)。
字段分三类：
- ticker：最新价、24h 涨跌幅、24h 成交额、24h 振幅（只需 ticker，用来粗筛）；
- kline：N 日涨跌、距 N 日高/低点、新高/新低、均线多头、上穿/下穿均线、MACD 金叉/死叉、RSI、KDJ J 值、
  BOLL 突破/收口、放量倍数、唐奇安突破、Vegas 隧道上方（按所选周期取 K 线，复用 core/indicators）；
- contract：资金费率、24h 持仓量变化、多空比（对候选币再拉合约数据）。
流程：ticker 粗筛 → 候选按成交额取前 max_candidates → 限速并发拉 K 线（内存 TTL 缓存）→ 计算条件 → 命中数加权得分。
所有数据只读，不涉及任何下单。
"""
from __future__ import annotations
from ..i18n import tr

import asyncio
import json
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np

from . import indicators as I
from ..config import config_dir

PERIOD_SEC = {"15m": 900, "1h": 3600, "4h": 14400, "1d": 86400}
PERIODS = list(PERIOD_SEC)
STABLES = {"USDT", "USDC", "DAI", "TUSD", "FDUSD", "USDD", "BUSD", "USDE", "PYUSD", "USDP", "EUR", "USD1"}

# key: (名称, 类别, 类型 num/sig, 单位, 默认值, 是否用周期, N 的含义或 None, 默认 N)
FIELDS: dict[str, tuple] = {
    "price": (tr("最新价"), "ticker", "num", "USDT", 0.0, False, None, 0),
    "change24": (tr("24h 涨跌幅"), "ticker", "num", "%", 5.0, False, None, 0),
    "qvol": (tr("24h 成交额"), "ticker", "num", "USDT", 1e7, False, None, 0),
    "amplitude": (tr("24h 振幅"), "ticker", "num", "%", 8.0, False, None, 0),
    "ret_n": (tr("N 日涨跌幅"), "kline", "num", "%", 10.0, False, tr("天数"), 7),
    "dist_high": (tr("距 N 日高点回撤"), "kline", "num", "%", 5.0, False, tr("天数"), 30),
    "dist_low": (tr("距 N 日低点涨幅"), "kline", "num", "%", 5.0, False, tr("天数"), 30),
    "new_high": (tr("创 N 周期新高"), "kline", "sig", "", 0.0, True, tr("根数"), 20),
    "new_low": (tr("创 N 周期新低"), "kline", "sig", "", 0.0, True, tr("根数"), 20),
    "ma_bull": (tr("均线多头排列 MA5>MA10>MA20"), "kline", "sig", "", 0.0, True, None, 0),
    "ema_bull": (tr("EMA 多头排列 12>26>50"), "kline", "sig", "", 0.0, True, None, 0),
    "cross_up_ma": (tr("价格上穿 MA(N)"), "kline", "sig", "", 0.0, True, tr("均线周期"), 20),
    "cross_down_ma": (tr("价格下穿 MA(N)"), "kline", "sig", "", 0.0, True, tr("均线周期"), 20),
    "macd_golden": (tr("MACD 金叉"), "kline", "sig", "", 0.0, True, None, 0),
    "macd_dead": (tr("MACD 死叉"), "kline", "sig", "", 0.0, True, None, 0),
    "rsi": ("RSI", "kline", "num", "", 70.0, True, tr("RSI 周期"), 14),
    "kdj_j": (tr("KDJ 的 J 值"), "kline", "num", "", 100.0, True, None, 0),
    "boll_up": (tr("突破 BOLL 上轨"), "kline", "sig", "", 0.0, True, tr("BOLL 周期"), 20),
    "boll_down": (tr("跌破 BOLL 下轨"), "kline", "sig", "", 0.0, True, tr("BOLL 周期"), 20),
    "boll_squeeze": (tr("BOLL 带宽（收口）"), "kline", "num", "%", 5.0, True, tr("BOLL 周期"), 20),
    "vol_ratio": (tr("放量倍数（相对前 N 根均量）"), "kline", "num", tr("倍"), 2.0, True, tr("均量周期"), 20),
    "donchian_up": (tr("突破唐奇安上轨"), "kline", "sig", "", 0.0, True, tr("通道周期"), 20),
    "vegas_above": (tr("站上 Vegas 隧道"), "kline", "sig", "", 0.0, True, None, 0),
    "funding": (tr("资金费率"), "contract", "num", "%", 0.05, False, None, 0),
    "oi_chg": (tr("24h 持仓量变化"), "contract", "num", "%", 10.0, False, None, 0),
    "ls_ratio": (tr("多空比"), "contract", "num", "", 1.5, False, None, 0),
}
OPS = [">", ">=", "<", "<="]


def field_name(key: str) -> str:
    return FIELDS[key][0]


def field_kind(key: str) -> str:
    return FIELDS[key][1]


def is_signal(key: str) -> bool:
    return FIELDS[key][2] == "sig"


@dataclass
class Condition:
    field: str
    op: str = ">"
    value: float = 0.0
    period: str = "1h"
    n: int = 0
    weight: float = 1.0

    def __post_init__(self):
        if self.field not in FIELDS:
            raise ValueError(tr('未知条件字段：{v0}', v0=self.field))
        if self.op not in OPS and not is_signal(self.field):
            raise ValueError(tr('未知比较符：{v0}', v0=self.op))
        if self.period not in PERIOD_SEC:
            raise ValueError(tr('不支持的周期：{v0}', v0=self.period))
        if not self.n:
            self.n = int(FIELDS[self.field][7])

    def label(self) -> str:
        name, _, typ, unit, _, uses_p, nlabel, _ = FIELDS[self.field]
        base = name.replace("N", str(self.n)) if nlabel else name
        if self.field == "rsi":
            base = f"RSI({self.n})"
        pre = f"[{self.period}] " if uses_p else ""
        if typ == "sig":
            return f"{pre}{base}"
        return f"{pre}{base} {self.op} {self.value:g}{unit}"


@dataclass
class Scheme:
    name: str
    conditions: list[Condition] = field(default_factory=list)
    logic: str = "and"                  # and / or
    exchange: str = "okx"
    market: str = "spot"                # spot / swap
    quote: str = "USDT"
    builtin: bool = False
    desc: str = ""
    min_qvol: float = 5e6               # 流动性底线：24h 成交额低于它的币不参与（与条件逻辑无关）
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])

    def to_dict(self) -> dict:
        d = asdict(self)
        d.pop("builtin", None)
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Scheme":
        conds = [Condition(**c) for c in d.get("conditions", [])]
        return cls(name=d["name"], conditions=conds, logic=d.get("logic", "and"), exchange=d.get("exchange", "okx"),
                   market=d.get("market", "spot"), quote=d.get("quote", "USDT"), desc=d.get("desc", ""),
                   min_qvol=float(d.get("min_qvol", 5e6)),
                   id=d.get("id") or uuid.uuid4().hex[:8])


def C(field_, op=">", value=0.0, period="1h", n=0, w=1.0) -> Condition:
    return Condition(field_, op, value, period, n, w)


PRESETS: list[Scheme] = [
    Scheme(tr("强势突破"), [C("change24", ">", 3), C("new_high", period="1h", n=24), C("vol_ratio", ">", 1.5, "1h")],
           "and", builtin=True, id="p_breakout", desc=tr("24h 上涨且放量创新高"), min_qvol=2e7),
    Scheme(tr("超跌反弹"), [C("rsi", "<", 30, "1h"), C("dist_high", ">", 15, n=30), C("macd_golden", period="1h")],
           "or", builtin=True, id="p_rebound", desc=tr("RSI 超卖、远离 30 日高点或 MACD 金叉（满足任一，命中越多得分越高）"), min_qvol=1e7),
    Scheme(tr("放量异动"), [C("vol_ratio", ">", 3, "1h"), C("change24", ">", 2)],
           "and", builtin=True, id="p_volume", desc=tr("成交量显著放大且上涨"), min_qvol=1e7),
    Scheme(tr("均线多头"), [C("ma_bull", period="4h"), C("ema_bull", period="4h"), C("vegas_above", period="4h")],
           "and", builtin=True, id="p_bull", desc=tr("4h 均线多头排列且站上 Vegas 隧道"), min_qvol=1e7),
    Scheme(tr("资金费率极端"), [C("funding", ">", 0.05), C("funding", "<", -0.03)],
           "or", builtin=True, id="p_funding", desc=tr("资金费率过高或过低（合约情绪极端）"), min_qvol=2e7),
    Scheme(tr("持仓量激增"), [C("oi_chg", ">", 10), C("change24", ">", 2)],
           "and", builtin=True, id="p_oi", desc=tr("持仓量 24h 增长且价格上行"), min_qvol=2e7),
    Scheme(tr("低波动收敛"), [C("boll_squeeze", "<", 4, "1h"), C("amplitude", "<", 6)],
           "and", builtin=True, id="p_squeeze", desc=tr("BOLL 收口、振幅小，等待方向选择"), min_qvol=1e7),
]


# ------------------------------------------------------------------ 条件计算（纯函数）
def _arr(candles) -> tuple[np.ndarray, ...]:
    return (np.array([c.open for c in candles], float), np.array([c.high for c in candles], float),
            np.array([c.low for c in candles], float), np.array([c.close for c in candles], float),
            np.array([c.volume for c in candles], float))


def ticker_value(key: str, t) -> float | None:
    if key == "price":
        return float(t.last)
    if key == "change24":
        return float(t.change_pct) if t.open24h else None
    if key == "qvol":
        return float(t.quote_vol24h)
    if key == "amplitude":
        return (t.high24h - t.low24h) / t.low24h * 100 if t.low24h else None
    raise KeyError(key)


def kline_value(cond: Condition, candles) -> float | bool | None:
    """返回数值或布尔（信号）；K 线不足返回 None。"""
    k, n = cond.field, cond.n
    if not candles:
        return None
    o, h, l, c, v = _arr(candles)
    last = len(c) - 1
    if k in ("ret_n", "dist_high", "dist_low"):          # 日线口径：candles 为 1d
        if len(c) < 2:
            return None
        m = min(n, len(c) - 1)
        if k == "ret_n":
            return (c[-1] / c[-1 - m] - 1) * 100 if c[-1 - m] else None
        if k == "dist_high":
            hh = h[-n:].max()
            return (1 - c[-1] / hh) * 100 if hh else None
        ll = l[-n:].min()
        return (c[-1] / ll - 1) * 100 if ll else None
    if k in ("new_high", "new_low"):
        if len(c) < n + 1:
            return None
        return bool(c[-1] >= h[-n - 1:-1].max()) if k == "new_high" else bool(c[-1] <= l[-n - 1:-1].min())
    if k == "ma_bull":
        if len(c) < 21:
            return None
        a, b, d = I.ma(c, 5)[-1], I.ma(c, 10)[-1], I.ma(c, 20)[-1]
        return bool(c[-1] > a > b > d)
    if k == "ema_bull":
        if len(c) < 51:
            return None
        a, b, d = I.ema(c, 12)[-1], I.ema(c, 26)[-1], I.ema(c, 50)[-1]
        return bool(c[-1] > a > b > d)
    if k in ("cross_up_ma", "cross_down_ma"):
        if len(c) < n + 2:
            return None
        m = I.ma(c, n)
        if k == "cross_up_ma":
            return bool(c[-2] <= m[-2] and c[-1] > m[-1])
        return bool(c[-2] >= m[-2] and c[-1] < m[-1])
    if k in ("macd_golden", "macd_dead"):
        if len(c) < 35:
            return None
        dif, dea, _ = I.macd(c)
        if k == "macd_golden":
            return bool(dif[-2] <= dea[-2] and dif[-1] > dea[-1])
        return bool(dif[-2] >= dea[-2] and dif[-1] < dea[-1])
    if k == "rsi":
        r = I.rsi(c, n)
        return None if np.isnan(r[-1]) else float(r[-1])
    if k == "kdj_j":
        if len(c) < 10:
            return None
        return float(I.kdj(h, l, c)[2][-1])
    if k in ("boll_up", "boll_down", "boll_squeeze"):
        if len(c) < n + 1:
            return None
        mid, up, lo = I.boll(c, n)
        if np.isnan(up[-1]):
            return None
        if k == "boll_up":
            return bool(c[-1] > up[-1])
        if k == "boll_down":
            return bool(c[-1] < lo[-1])
        return float((up[-1] - lo[-1]) / mid[-1] * 100) if mid[-1] else None
    if k == "vol_ratio":
        if len(c) < n + 1:
            return None
        base = v[-n - 1:-1].mean()
        return float(v[-1] / base) if base else None
    if k == "donchian_up":
        if len(c) < n + 1:
            return None
        up = I.donchian(h, l, n)[0]
        return bool(c[-1] > up[-2]) if not np.isnan(up[-2]) else None
    if k == "vegas_above":
        if len(c) < 170:
            return None
        t = I.vegas(c)
        top = max(t["T1A"][-1], t["T1B"][-1])
        return None if np.isnan(top) else bool(c[-1] > top)
    raise KeyError(k)


def contract_value(key: str, info: dict | None) -> float | None:
    if not info:
        return None
    v = {"funding": info.get("funding"), "oi_chg": info.get("oi_chg"), "ls_ratio": info.get("ls")}[key]
    return None if v is None else float(v)


def compare(val, cond: Condition) -> bool:
    if val is None:
        return False
    if is_signal(cond.field):
        return bool(val)
    return {">": val > cond.value, ">=": val >= cond.value, "<": val < cond.value, "<=": val <= cond.value}[cond.op]


def combine(results: list[bool], conds: list[Condition], logic: str) -> tuple[bool, float]:
    """(是否入选, 得分 0-100)。得分 = 命中条件权重之和 / 总权重。无条件时不入选。"""
    if not conds:
        return False, 0.0
    tot = sum(c.weight for c in conds) or 1.0
    score = sum(c.weight for c, r in zip(conds, results) if r) / tot * 100
    ok = all(results) if logic == "and" else any(results)
    return ok, round(score, 1)


def needs_klines(scheme: Scheme) -> bool:
    return any(field_kind(c.field) == "kline" for c in scheme.conditions)


def klines_needed(cond: Condition) -> tuple[str, int]:
    """(周期, 根数)：N 日类用日线；其余用条件周期。"""
    if cond.field in ("ret_n", "dist_high", "dist_low"):
        return "1d", max(cond.n + 2, 10)
    if cond.field == "vegas_above":
        return cond.period, 200
    return cond.period, max(60, cond.n + 40)


# ------------------------------------------------------------------ 候选与结果
@dataclass
class Hit:
    symbol: str
    market: str
    price: float
    change24: float
    qvol: float
    score: float
    hits: list[str]
    spark: list[float]


def eligible(t, scheme: Scheme) -> bool:
    """计价币、稳定币、零价格过滤。"""
    parts = t.symbol.split("/")
    base, quote = parts[0], (parts[1] if len(parts) > 1 else "")
    if quote != scheme.quote or base.upper() in STABLES or not t.last:
        return False
    return t.symbol.endswith("/SWAP") if scheme.market == "swap" else len(parts) == 2


def adjusted_qvol(t, exchange: str) -> float:
    """OKX 永续 volCcy24h 为币本位数量，折算成 USDT；其余原样。"""
    if exchange == "okx" and t.symbol.endswith("/SWAP"):
        return float(t.quote_vol24h) * float(t.last)
    return float(t.quote_vol24h)


def prefilter(tickers, scheme: Scheme, max_candidates: int = 60) -> list:
    """ticker 粗筛：与逻辑下，ticker 类条件必须全部满足；或逻辑下仅当全部条件都是 ticker 类才能粗筛。
    结果按成交额降序取前 max_candidates。"""
    from types import SimpleNamespace as NS
    conds = scheme.conditions
    tconds = [c for c in conds if field_kind(c.field) == "ticker"]
    pool = []
    for t in tickers:
        if not eligible(t, scheme):
            continue
        tt = NS(symbol=t.symbol, last=t.last, open24h=t.open24h, high24h=t.high24h, low24h=t.low24h,
                quote_vol24h=adjusted_qvol(t, scheme.exchange), change_pct=t.change_pct)
        if tt.quote_vol24h < scheme.min_qvol:
            continue
        if tconds:
            res = [compare(ticker_value(c.field, tt), c) for c in tconds]
            if scheme.logic == "and" and not all(res):
                continue
            if scheme.logic == "or" and len(tconds) == len(conds) and not any(res):
                continue
        pool.append(tt)
    pool.sort(key=lambda x: -x.quote_vol24h)
    return pool[:max_candidates]


class KlineCache:
    """内存 TTL 缓存：键 (exchange, symbol, period)；15m/1h 缓存 60 秒，4h/1d 缓存 300 秒。"""

    def __init__(self, clock=time.time):
        self.clock, self.d = clock, {}

    @staticmethod
    def ttl(period: str) -> int:
        return 60 if period in ("15m", "1h") else 300

    def get(self, key, period, need: int):
        r = self.d.get((key, period))
        if r and self.clock() - r[0] < self.ttl(period) and len(r[1]) >= need:
            return r[1]
        return None

    def put(self, key, period, candles):
        self.d[(key, period)] = (self.clock(), candles)


async def run_screen(scheme: Scheme, tickers, get_candles, get_contract=None, progress=None, cache: KlineCache | None = None,
                     concurrency: int = 4, max_candidates: int = 60, delay: float = 0.03, now=None) -> list[Hit]:
    """执行筛选。get_candles(symbol, period, limit) / get_contract(symbol) 为异步函数。
    单个币拉取失败只跳过该币，不影响其它。progress(done, total, text) 可选。"""
    cache = cache or KlineCache()
    cands = prefilter(tickers, scheme, max_candidates)
    kconds = [c for c in scheme.conditions if field_kind(c.field) == "kline"]
    cconds = [c for c in scheme.conditions if field_kind(c.field) == "contract"]
    need: dict[str, int] = {}
    for c in kconds:
        p, n = klines_needed(c)
        need[p] = max(need.get(p, 0), n)
    sem = asyncio.Semaphore(concurrency)
    total = max(len(cands), 1)
    done = 0
    out: list[Hit] = []

    async def one(t):
        nonlocal done
        ks: dict[str, list] = {}
        info = None
        try:
            async with sem:
                for p, n in need.items():
                    key = (scheme.exchange, t.symbol)
                    got = cache.get(key, p, n)
                    if got is None:
                        got = await get_candles(t.symbol, p, n)
                        cache.put(key, p, got)
                        await asyncio.sleep(delay)
                    ks[p] = got
                if cconds and get_contract is not None:
                    info = await get_contract(t.symbol)
        except Exception:  # noqa: BLE001 单币失败只跳过
            done += 1
            if progress:
                progress(done, total, t.symbol)
            return
        results, hits = [], []
        for c in scheme.conditions:
            kind = field_kind(c.field)
            if kind == "ticker":
                val = ticker_value(c.field, t)
            elif kind == "kline":
                val = kline_value(c, ks.get(klines_needed(c)[0], []))
            else:
                val = contract_value(c.field, info)
            r = compare(val, c)
            results.append(r)
            if r:
                hits.append(c.label())
        ok, score = combine(results, scheme.conditions, scheme.logic)
        done += 1
        if progress:
            progress(done, total, t.symbol)
        if ok:
            base = next(iter(ks.values()), [])
            out.append(Hit(t.symbol, scheme.market, float(t.last), float(t.change_pct), float(t.quote_vol24h), score, hits,
                           [float(x.close) for x in base[-30:]]))

    await asyncio.gather(*(one(t) for t in cands))
    out.sort(key=lambda h: (-h.score, -h.qvol))

    async def fill_spark(h: Hit):               # 纯 ticker 条件的方案没拉过 K 线：补一条 1h 迷你走势
        try:
            async with sem:
                h.spark = [float(x.close) for x in (await get_candles(h.symbol, "1h", 30))[-30:]]
        except Exception:  # noqa: BLE001
            pass

    await asyncio.gather(*(fill_spark(h) for h in out[:30] if not h.spark))
    return out


# ------------------------------------------------------------------ 方案存取
class SchemeStore:
    """自定义方案（CRYPTOTRADING_HOME/screener_schemes.json）。预设方案内置、只读。"""

    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else Path(config_dir()) / "screener_schemes.json"
        self.custom: list[Scheme] = []
        self.load()

    def load(self):
        try:
            self.custom = [Scheme.from_dict(d) for d in json.loads(self.path.read_text(encoding="utf-8"))]
        except (OSError, ValueError, KeyError, TypeError):
            self.custom = []

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps([s.to_dict() for s in self.custom], ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.path)

    def all(self) -> list[Scheme]:
        return list(PRESETS) + self.custom

    def upsert(self, s: Scheme) -> Scheme:
        if s.builtin:
            raise ValueError(tr("预设方案不可覆盖，请另存为新方案"))
        for i, x in enumerate(self.custom):
            if x.id == s.id or x.name == s.name:
                s.id = x.id
                self.custom[i] = s
                break
        else:
            self.custom.append(s)
        self.save()
        return s

    def remove(self, sid: str) -> bool:
        n = len(self.custom)
        self.custom = [s for s in self.custom if s.id != sid]
        if len(self.custom) != n:
            self.save()
            return True
        return False
