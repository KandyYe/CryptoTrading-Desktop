# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""资产数据层（F19a）：汇总账户余额、快照库、盈亏、流水、组合。只读查询。"""
from __future__ import annotations
from ..i18n import tr

import json
import sqlite3
import time
from dataclasses import dataclass, field
from datetime import datetime

from ..config import config_dir

STABLES = {"USDT", "USDC", "USD", "BUSD", "FDUSD", "DAI"}
QUOTES = ("USDT", "USD", "BTC", "CNY")
SUBS = ("trading", "funding", "earn")


@dataclass
class AssetLine:
    account_id: str
    exchange: str
    sub: str            # trading/funding/earn
    asset: str
    free: float
    locked: float
    debt: float = 0.0
    value_usdt: float = 0.0
    exch_valued: bool = False   # 估值来自交易所

    @property
    def total(self) -> float:
        return self.free + self.locked


@dataclass
class Group:
    id: str
    name: str
    account_ids: list[str] = field(default_factory=list)
    builtin: bool = False


def convert(value_usdt: float, quote: str, btc_usdt: float = 0.0, usd_cny: float = 7.2) -> float:
    q = quote.upper()
    if q in ("USDT", "USD"):
        return value_usdt
    if q == "BTC":
        return value_usdt / btc_usdt if btc_usdt else 0.0
    if q == "CNY":
        return value_usdt * usd_cny
    raise ValueError(quote)


class SnapshotDB:
    def __init__(self, path=None):
        self.path = path or config_dir() / "assets.db"
        self.db = sqlite3.connect(str(self.path))
        self.db.execute("create table if not exists snap(ts integer, total real, detail text)")
        self.db.execute("create table if not exists meta(k text primary key, v text)")
        self.db.commit()

    def add(self, total: float, by_asset: dict[str, float], ts: float | None = None):
        self.db.execute("insert into snap values(?,?,?)",
                        (int(ts or time.time()), total, json.dumps(by_asset)))
        self.db.commit()

    def last(self):
        r = self.db.execute("select ts,total,detail from snap order by ts desc limit 1").fetchone()
        return (r[0], r[1], json.loads(r[2])) if r else None

    def first(self):
        r = self.db.execute("select ts,total,detail from snap order by ts asc limit 1").fetchone()
        return (r[0], r[1], json.loads(r[2])) if r else None

    def at_or_after(self, ts: float):
        r = self.db.execute("select ts,total,detail from snap where ts>=? order by ts asc limit 1",
                            (int(ts),)).fetchone()
        return (r[0], r[1], json.loads(r[2])) if r else None

    def series(self, since: float):
        return [(r[0], r[1]) for r in self.db.execute(
            "select ts,total from snap where ts>=? order by ts", (int(since),))]

    def set_principal(self, v: float):
        self.db.execute("insert or replace into meta values('principal',?)", (str(v),))
        self.db.commit()

    def principal(self):
        r = self.db.execute("select v from meta where k='principal'").fetchone()
        if r:
            return float(r[0])
        r = self.db.execute("select total from snap where total>0 order by ts asc limit 1").fetchone()
        return r[0] if r else 0.0


def local_midnight(now: float | None = None) -> float:
    d = datetime.fromtimestamp(now or time.time())
    return d.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()


class AssetService:
    """clients: {account_id: PrivateClient 类对象}；prices: async () -> {asset: usdt价}。"""

    def __init__(self, accounts, client_factory, price_fn, db: SnapshotDB | None = None,
                 groups_path=None, snapshot_interval=3600, now=None):
        self.accounts = list(accounts)
        self.client_factory = client_factory
        self.price_fn = price_fn
        self.db = db or SnapshotDB()
        self.groups_path = groups_path or config_dir() / "asset_groups.json"
        self.snapshot_interval = snapshot_interval
        self._now = now or time.time
        self.lines: list[AssetLine] = []
        self.prices: dict[str, float] = {}
        self.errors: dict[str, str] = {}
        self.updated_at = 0.0

    # ---- 汇总 ----
    def _value(self, asset: str, qty: float) -> float:
        if asset in STABLES:
            return qty
        return qty * self.prices.get(asset, 0.0)

    def unpriced(self) -> set[str]:
        """持有但取不到报价的币种（不计入占比与总额）。"""
        return {l.asset for l in self.lines if not l.exch_valued and l.asset not in STABLES and l.total > 0
                and self.prices.get(l.asset, 0.0) <= 0}

    async def refresh(self, snapshot: bool = True) -> list[AssetLine]:
        self.prices = dict(await self.price_fn() or {})
        lines: list[AssetLine] = []
        self.errors = {}
        for acc in self.accounts:
            cl = self.client_factory(acc)
            for sub, fn in (("trading", "fetch_balances"), ("funding", "fetch_funding_balances"),
                            ("earn", "fetch_earn_balances")):
                f = getattr(cl, fn, None)
                if not f:
                    continue
                try:
                    bals = await f()
                except Exception as e:  # 单账户失败不影响其他
                    self.errors[f"{acc.id}:{sub}"] = str(e)
                    continue
                for b in bals:
                    ln = AssetLine(acc.id, acc.exchange, sub, b.asset, b.free, b.locked,
                                   getattr(b, "debt", 0.0))
                    vu = getattr(b, "value_usd", None)
                    if vu is not None and (vu > 0 or ln.total == 0):
                        ln.value_usdt, ln.exch_valued = vu, True
                    else:
                        ln.value_usdt = self._value(b.asset, ln.total)
                    lines.append(ln)
        self.lines = lines
        self.updated_at = self._now()
        if snapshot and not self.unpriced():
            self.maybe_snapshot()
        return lines

    def total_usdt(self, account_ids=None, sub=None) -> float:
        return sum(l.value_usdt for l in self._sel(account_ids, sub))

    def _sel(self, account_ids=None, sub=None):
        ids = set(account_ids) if account_ids is not None else None
        return [l for l in self.lines if (ids is None or l.account_id in ids) and (sub is None or l.sub == sub)]

    def by_asset(self, account_ids=None, sub=None) -> dict[str, dict]:
        out: dict[str, dict] = {}
        for l in self._sel(account_ids, sub):
            d = out.setdefault(l.asset, {"free": 0.0, "locked": 0.0, "debt": 0.0, "value": 0.0})
            d["free"] += l.free
            d["locked"] += l.locked
            d["debt"] += l.debt
            d["value"] += l.value_usdt
        return dict(sorted(out.items(), key=lambda kv: -kv[1]["value"]))

    # ---- 快照与盈亏 ----
    def maybe_snapshot(self, force: bool = False) -> bool:
        last = self.db.last()
        now = self._now()
        if not force and last and now - last[0] < self.snapshot_interval:
            return False
        self.db.add(self.total_usdt(), {a: d['value'] for a, d in self.by_asset().items()}, now)
        return True

    def pnl(self, quote: str = "USDT") -> dict:
        now_total = self.total_usdt()
        today = self.db.at_or_after(local_midnight(self._now()))
        base_today = today[1] if today else now_total
        principal = self.db.principal()
        btc = self.prices.get("BTC", 0.0)
        c = lambda v: convert(v, quote, btc)
        hist = now_total - principal if principal > 0 else None
        return {
            "total": c(now_total),
            "today": c(now_total - base_today),
            "today_pct": (now_total - base_today) / base_today * 100 if base_today else 0.0,
            "history": c(hist) if hist is not None else None,
            "history_pct": hist / principal * 100 if hist is not None else None,
            "principal": c(principal),
        }

    def coin_day_change(self) -> dict[str, float]:
        """币种价值日变化（USDT 价值相对今日 0 点快照），币数变化以价值/价格近似。"""
        today = self.db.at_or_after(local_midnight(self._now()))
        if not today:
            return {}
        cur = {a: d["value"] for a, d in self.by_asset().items()}
        return {a: cur.get(a, 0.0) - today[2].get(a, 0.0) for a in set(cur) | set(today[2])}

    def trend(self, days: int):
        return self.db.series(self._now() - days * 86400)

    def coin_series(self, asset: str, days: int = 30) -> list[float]:
        """某币种价值走势（USDT），来自小时快照；无数据返回空列表。"""
        since = int(self._now() - days * 86400)
        out = []
        for (raw,) in self.db.db.execute("select detail from snap where ts>=? order by ts", (since,)):
            try:
                v = json.loads(raw).get(asset)
            except Exception:
                v = None
            if v is not None:
                out.append(float(v))
        return out

    def coin_rows(self, account_ids=None, sub=None, hide_small: bool = False, threshold: float = 1.0) -> list[dict]:
        """币种分布表行：按币种合并。"""
        data = self.by_asset(account_ids, sub)
        total = sum(d["value"] for d in data.values()) or 1.0
        chg = self.coin_day_change()
        rows = []
        for a, d in data.items():
            if hide_small and d["value"] < threshold:
                continue
            qty = d["free"] + d["locked"]
            rows.append({"asset": a, "qty": qty, "value": d["value"], "pct": d["value"] / total * 100,
                         "pnl": chg.get(a, 0.0), "free": d["free"], "locked": d["locked"], "debt": d["debt"],
                         "noquote": a in self.unpriced()})
        return rows

    def account_breakdown(self, asset: str, account_ids=None) -> list[tuple[str, float]]:
        names = {a.id: f"{a.exchange.upper()} · {a.name}" for a in self.accounts}
        out: dict[str, float] = {}
        for l in self._sel(account_ids):
            if l.asset == asset:
                out[names.get(l.account_id, l.account_id)] = out.get(names.get(l.account_id, l.account_id), 0.0) + l.value_usdt
        return sorted(out.items(), key=lambda kv: -kv[1])

    async def transfer(self, account_id: str, asset: str, qty: float, src: str, dst: str) -> dict:
        """同账户内划转（写操作，调用前界面须二次确认）。"""
        if qty <= 0 or src == dst:
            raise ValueError(tr("划转参数无效"))
        acc = next((a for a in self.accounts if a.id == account_id), None)
        if acc is None:
            raise ValueError(tr("账户不存在"))
        cli = self.client_factory(acc)
        fn = getattr(cli, "transfer", None)
        if fn is None:
            raise NotImplementedError(tr("该交易所暂未接入划转接口"))
        return await fn(asset, qty, src, dst)

    # ---- 流水 ----
    async def fetch_ledger(self, account_ids=None) -> list[dict]:
        rows = []
        ids = set(account_ids) if account_ids is not None else None
        for acc in self.accounts:
            if ids is not None and acc.id not in ids:
                continue
            f = getattr(self.client_factory(acc), "fetch_ledger", None)
            if not f:
                continue
            try:
                entries = await f()
            except Exception as e:
                self.errors[f"{acc.id}:ledger"] = str(e)
                continue
            for e in entries:
                rows.append({"ts": e.ts, "account": f"{acc.exchange}:{acc.name}", "sub": e.account,
                             "asset": e.asset, "type": e.type, "amount": e.amount, "balance": e.balance})
        return sorted(rows, key=lambda r: -r["ts"])

    # ---- 组合 ----
    def groups(self) -> list[Group]:
        out = [Group("all", tr("全部资产"), [a.id for a in self.accounts], True)]
        for ex in dict.fromkeys(a.exchange for a in self.accounts):
            out.append(Group(f"ex:{ex}", ex.upper(), [a.id for a in self.accounts if a.exchange == ex], True))
        out += self._load_custom()
        return out

    def _load_custom(self) -> list[Group]:
        try:
            raw = json.loads(self.groups_path.read_text("utf-8"))
        except Exception:
            return []
        valid = {a.id for a in self.accounts}
        return [Group(g["id"], g["name"], [i for i in g["account_ids"] if i in valid]) for g in raw]

    def _save_custom(self, gs: list[Group]):
        self.groups_path.parent.mkdir(parents=True, exist_ok=True)
        self.groups_path.write_text(json.dumps(
            [{"id": g.id, "name": g.name, "account_ids": g.account_ids} for g in gs],
            ensure_ascii=False, indent=1), "utf-8")

    def add_group(self, name: str, account_ids: list[str]) -> Group:
        gs = self._load_custom()
        g = Group(f"g{int(self._now() * 1000)}", name, list(account_ids))
        gs.append(g)
        self._save_custom(gs)
        return g

    def update_group(self, gid: str, name=None, account_ids=None):
        gs = self._load_custom()
        for g in gs:
            if g.id == gid:
                g.name = name or g.name
                if account_ids is not None:
                    g.account_ids = list(account_ids)
        self._save_custom(gs)

    def remove_group(self, gid: str):
        self._save_custom([g for g in self._load_custom() if g.id != gid])
