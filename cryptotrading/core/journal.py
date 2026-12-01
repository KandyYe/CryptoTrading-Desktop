# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""复盘数据层（F24a）：成交入库、归集为完整交易、MAE/MFE、CSV 导入。

- 成交 Fill：账户/交易所/币种/方向(buy|sell)/数量/价格/手续费/资金费/时间(ms)/来源/策略名。
- 归集规则：同账户+同币种+同市场，从持仓 0 开仓到再次归零为一笔 Trade；加减仓并入；
  反手（一笔成交跨过零）拆成两笔，平仓部分归旧交易，余量开新交易。
- 数据存 CRYPTOTRADING_HOME/data/journal.sqlite（可传 path）。不含任何密钥。
"""
from __future__ import annotations
from ..i18n import tr

import csv
import hashlib
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

from ..config import config_dir

SCHEMA_VERSION = 3
SOURCES = ("exchange", "chart", "multi", "bot", "dca", "grid", "csv", "manual")


@dataclass
class Fill:
    account: str
    exchange: str
    symbol: str
    side: str  # buy / sell
    qty: float
    price: float
    ts: int  # ms
    fee: float = 0.0
    funding: float = 0.0
    market: str = "spot"
    source: str = "exchange"
    strategy: str = ""
    ext_id: str = ""
    pos_side: str = ""   # long / short（双向持仓）；空=净持仓模式
    pnl: float = 0.0     # 交易所给出的已实现盈亏（OKX fillPnl 等）
    ct_val: float = 1.0  # 合约面值
    leverage: float = 1.0
    order_id: str = ""
    exec_type: str = ""

    def uid(self) -> str:
        if self.ext_id:
            base = f"{self.exchange}|{self.account}|{self.ext_id}"
        else:
            base = f"{self.exchange}|{self.account}|{self.symbol}|{self.side}|{self.qty}|{self.price}|{self.ts}"
        return hashlib.sha1(base.encode()).hexdigest()


@dataclass
class Trade:
    account: str
    exchange: str
    symbol: str
    market: str
    direction: str  # long / short
    open_ts: int
    close_ts: int = 0
    entry_avg: float = 0.0
    exit_avg: float = 0.0
    max_qty: float = 0.0
    pnl: float = 0.0  # 已实现盈亏（未扣费）
    fee: float = 0.0
    funding: float = 0.0
    risk: float = 0.0  # 初始风险（用于 R 倍数），可为 0
    source: str = ""
    strategy: str = ""
    closed: bool = False
    fills: list = field(default_factory=list)
    pos_side: str = ""
    ct_val: float = 1.0
    leverage: float = 1.0
    ex_pnl: bool = False  # pnl 取自交易所
    truncated: bool = False  # 历史截断残段（交易所无对应仓位），默认不计入
    lever_src: str = ""
    kind: str = ""  # 部分平仓/全部平仓/强平
    ratio: float = 0.0  # 交易所给出的收益率(小数)
    mae: float = 0.0  # 最大不利波动（价格差，>=0）
    mfe: float = 0.0

    @property
    def key(self) -> str:
        return f"{self.account}|{self.exchange}|{self.symbol}|{self.market}|{self.open_ts}"

    @property
    def net_pnl(self) -> float:
        return self.pnl - self.fee + self.funding

    @property
    def duration_ms(self) -> int:
        return max(0, (self.close_ts or self.open_ts) - self.open_ts)

    @property
    def return_pct(self) -> float:
        cost = self.margin
        return self.net_pnl / cost * 100 if cost else 0.0

    @property
    def notional(self) -> float:
        return self.entry_avg * self.max_qty * (self.ct_val or 1.0)

    @property
    def margin(self) -> float:
        """保证金 = 开仓均价×最大持仓×面值/杠杆。"""
        return self.notional / (self.leverage or 1.0)

    @property
    def notional_return_pct(self) -> float:
        return self.net_pnl / self.notional * 100 if self.notional else 0.0

    @property
    def r_multiple(self):
        return self.net_pnl / self.risk if self.risk else None


def _is_close_fill(f: Fill) -> bool:
    ps = f.pos_side
    return (ps == "long" and f.side == "sell") or (ps == "short" and f.side == "buy")


def match_trade(f: Fill, cands):
    """把成交挂到最贴合的交易：按 posSide 精确匹配；窗口为开仓前 1 分钟～平仓后 1 分钟；
    平仓方向的成交归先平的旧仓，开仓方向的成交归后开的新仓（相邻交易不互相抢成交）。"""
    best, score = None, None
    close_dir = _is_close_fill(f)
    for t in cands:
        if f.pos_side and f.pos_side != "net" and t.pos_side and t.pos_side != f.pos_side:
            continue
        if not (t.open_ts - 60_000 <= f.ts <= t.close_ts + 60_000):
            continue
        inside = t.open_ts <= f.ts <= t.close_ts
        # 越贴合越好：窗口内优先；窗口外按到边界的距离；方向倾向
        dist = 0 if inside else min(abs(f.ts - t.open_ts), abs(f.ts - t.close_ts))
        pref = 0
        if f.pos_side in ("long", "short"):
            near_close = abs(f.ts - t.close_ts) <= 60_000
            near_open = abs(f.ts - t.open_ts) <= 60_000
            if close_dir and near_open and not near_close:
                pref = 1   # 平仓成交不该归到刚开的仓
            if not close_dir and near_close and not near_open:
                pref = 1   # 开仓成交不该归到刚平的仓
            if close_dir and near_close:
                pref = -1
            if not close_dir and near_open:
                pref = -1
        sc = (dist > 0, pref, dist, t.open_ts)
        if score is None or sc < score:
            best, score = t, sc
    return best


def trade_summary(t: "Trade") -> dict:
    """单笔汇总：开/平仓均价、最大持仓、手续费、资金费。"""
    return {"entry_avg": t.entry_avg, "exit_avg": t.exit_avg, "max_qty": t.max_qty,
            "fee": t.fee, "funding": t.funding, "n_fills": len(t.fills)}


def aggregate(fills: list[Fill]) -> list[Trade]:
    """把成交按时间归集为交易。"""
    groups: dict[tuple, list[Fill]] = {}
    for f in sorted(fills, key=lambda x: x.ts):
        groups.setdefault((f.account, f.exchange, f.symbol, f.market, f.pos_side), []).append(f)
    trades: list[Trade] = []
    for (acc, ex, sym, mk, ps), fs in groups.items():
        if mk == "spot" and not ps:
            ps = "long"   # 现货不能做空：无持仓时的卖出（成本在窗口外/充值来的币）忽略，超量卖出不反手
        pos = 0.0
        hedge = ps in ("long", "short")   # "net"/"" 为净持仓模式（可反手）
        cur: Trade | None = None
        e_cost = e_qty = x_cost = x_qty = 0.0
        for f in fs:
            signed = f.qty if f.side == "buy" else -f.qty
            remain = abs(signed)
            sgn = 1 if signed > 0 else -1
            fee_unit = f.fee / f.qty if f.qty else 0.0
            fund_unit = f.funding / f.qty if f.qty else 0.0
            while remain > 1e-12:
                if hedge and cur is not None and abs(pos) > 1e-12 and (pos > 0) != (sgn > 0) \
                        and remain > abs(pos) + 1e-12:
                    remain = abs(pos)   # 双向持仓：平仓超量不反手
                if hedge and (cur is None or abs(pos) < 1e-12) and \
                        (sgn > 0) != (ps == "long"):
                    break               # 双向持仓：无仓位时的反向成交（历史截断）忽略
                if cur is None or abs(pos) < 1e-12:
                    cur = Trade(acc, ex, sym, mk, "long" if sgn > 0 else "short", f.ts,
                                source=f.source, strategy=f.strategy, pos_side=ps)
                    trades.append(cur)
                    pos = 0.0
                    e_cost = e_qty = x_cost = x_qty = 0.0
                same = pos == 0 or (pos > 0) == (sgn > 0)
                if same:
                    q = remain
                    e_cost += q * f.price
                    e_qty += q
                    pos += sgn * q
                    cur.max_qty = max(cur.max_qty, abs(pos))
                else:
                    q = min(remain, abs(pos))
                    x_cost += q * f.price
                    x_qty += q
                    pos += sgn * q
                    if abs(pos) < 1e-12:
                        pos = 0.0
                cur.fills.append(f)
                if f.ct_val and f.ct_val != 1.0:
                    cur.ct_val = f.ct_val
                if f.leverage and f.leverage != 1.0:
                    cur.leverage = f.leverage
                if not same and f.pnl:
                    cur.ex_pnl = True
                    cur.pnl += f.pnl * q / f.qty
                cur.fee += fee_unit * q
                cur.funding += fund_unit * q
                cur.entry_avg = e_cost / e_qty if e_qty else 0.0
                cur.exit_avg = x_cost / x_qty if x_qty else 0.0
                if x_qty:
                    m = 1 if cur.direction == "long" else -1
                    if not cur.ex_pnl:
                        cur.pnl = (cur.exit_avg - cur.entry_avg) * x_qty * m * (cur.ct_val or 1.0)
                remain -= q
                if pos == 0.0 and cur is not None:
                    cur.closed = True
                    cur.close_ts = f.ts
                    cur = None
    trades.sort(key=lambda t: t.open_ts)
    return trades


def compute_mae_mfe(trade: Trade, candles) -> tuple[float, float]:
    """candles: 迭代 (ts, open, high, low, close)。取开平仓区间内的最大不利/有利价格波动。"""
    hi, lo = None, None
    end = trade.close_ts or float("inf")
    for ts, _o, h, l, _c in candles:
        if ts < trade.open_ts or ts > end:
            continue
        hi = h if hi is None else max(hi, h)
        lo = l if lo is None else min(lo, l)
    if hi is None:
        return 0.0, 0.0
    if trade.direction == "long":
        mae, mfe = trade.entry_avg - lo, hi - trade.entry_avg
    else:
        mae, mfe = hi - trade.entry_avg, trade.entry_avg - lo
    trade.mae, trade.mfe = max(0.0, mae), max(0.0, mfe)
    return trade.mae, trade.mfe


CSV_COLS = ("ts", "exchange", "account", "symbol", "side", "qty", "price", "fee", "funding", "market", "strategy")


def parse_csv(path) -> list[Fill]:
    """CSV 表头：ts(毫秒或 ISO 时间),exchange,account,symbol,side,qty,price[,fee,funding,market,strategy]。"""
    from datetime import datetime, timezone
    out = []
    with open(path, newline="", encoding="utf-8-sig") as fh:
        for row in csv.DictReader(fh):
            raw = str(row["ts"]).strip()
            if raw.isdigit():
                ts = int(raw)
            else:
                dt = datetime.fromisoformat(raw)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                ts = int(dt.timestamp() * 1000)
            side = row["side"].strip().lower()
            if side not in ("buy", "sell"):
                raise ValueError(tr('side 非法: {v0}', v0=side))
            out.append(Fill(row.get("account") or "csv", (row.get("exchange") or "okx").lower(),
                            row["symbol"].strip().upper(), side, float(row["qty"]), float(row["price"]),
                            ts, float(row.get("fee") or 0), float(row.get("funding") or 0),
                            (row.get("market") or "spot").lower(), "csv", row.get("strategy") or ""))
    return out


class Journal:
    def __init__(self, path=None):
        if path is None:
            d = Path(config_dir()) / "data"
            d.mkdir(parents=True, exist_ok=True)
            path = d / "journal.sqlite"
        self.path = str(path)
        self.db = sqlite3.connect(self.path, timeout=30, check_same_thread=False)
        if self.path != ":memory:":
            try:
                self.db.execute("PRAGMA journal_mode=WAL")
            except sqlite3.DatabaseError:
                pass
        self.db.execute("PRAGMA busy_timeout=30000")
        self.db.execute("""CREATE TABLE IF NOT EXISTS fills(uid TEXT PRIMARY KEY, account TEXT, exchange TEXT,
            symbol TEXT, market TEXT, side TEXT, qty REAL, price REAL, fee REAL, funding REAL, ts INTEGER,
            source TEXT, strategy TEXT)""")
        self.db.execute("""CREATE TABLE IF NOT EXISTS reviews(key TEXT PRIMARY KEY, reviewed INTEGER DEFAULT 0,
            tags TEXT DEFAULT '')""")
        cols = {r[1] for r in self.db.execute("PRAGMA table_info(fills)")}
        for c, t in (("pos_side", "TEXT DEFAULT ''"), ("pnl", "REAL DEFAULT 0"), ("ct_val", "REAL DEFAULT 1"),
                     ("leverage", "REAL DEFAULT 1"), ("order_id", "TEXT DEFAULT ''"),
                     ("exec_type", "TEXT DEFAULT ''")):
            if c not in cols:
                self.db.execute(f"ALTER TABLE fills ADD COLUMN {c} {t}")
        self.db.execute("CREATE TABLE IF NOT EXISTS sync_cursor(account TEXT PRIMARY KEY, ts INTEGER)")
        self.db.execute("""CREATE TABLE IF NOT EXISTS pos_hist(uid TEXT PRIMARY KEY, account TEXT, exchange TEXT,
            symbol TEXT, market TEXT, direction TEXT, pos_side TEXT, open_ts INTEGER, close_ts INTEGER,
            entry REAL, exit REAL, qty REAL, pnl REAL, fee REAL, funding REAL, ratio REAL, lever REAL,
            ct_val REAL, kind TEXT, pos_id TEXT)""")
        self.db.execute("CREATE TABLE IF NOT EXISTS open_pos(account TEXT, symbol TEXT, pos_side TEXT, "
                        "PRIMARY KEY(account,symbol,pos_side))")
        self.db.execute("CREATE TABLE IF NOT EXISTS hist_accounts(account TEXT PRIMARY KEY)")
        ver = self.db.execute("PRAGMA user_version").fetchone()[0]
        if ver < SCHEMA_VERSION:   # 数据版本升级：清掉交易所同步游标，下次同步全量重拉并补全字段
            self.db.execute("DELETE FROM sync_cursor")
            if ver < 3:   # v3：旧 pos_hist 把复用的 posId 合并成一笔，清掉重拉
                self.db.execute("DELETE FROM pos_hist")
            self.db.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
        self.db.commit()

    def get_cursor(self, account: str) -> int:
        r = self.db.execute("SELECT ts FROM sync_cursor WHERE account=?", (account,)).fetchone()
        return int(r[0]) if r else 0

    def set_cursor(self, account: str, ts: int):
        self.db.execute("INSERT OR REPLACE INTO sync_cursor VALUES(?,?)", (account, int(ts)))
        self.db.commit()

    def reviews(self) -> dict:
        """{trade_key: (reviewed:bool, [tags])}"""
        return {k: (bool(r), [t for t in tg.split(",") if t])
                for k, r, tg in self.db.execute("SELECT key,reviewed,tags FROM reviews")}

    def set_review(self, key: str, reviewed: bool | None = None, tags: list | None = None):
        old = self.reviews().get(key, (False, []))
        rv = old[0] if reviewed is None else reviewed
        tg = old[1] if tags is None else tags
        self.db.execute("INSERT OR REPLACE INTO reviews VALUES(?,?,?)", (key, int(rv), ",".join(tg)))
        self.db.commit()

    def add_fills(self, fills: list[Fill]) -> int:
        n = 0
        for f in fills:
            cur = self.db.execute(
                "INSERT OR IGNORE INTO fills(uid,account,exchange,symbol,market,side,qty,price,fee,funding,ts,"
                "source,strategy,pos_side,pnl,ct_val,leverage,order_id,exec_type) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (f.uid(), f.account, f.exchange, f.symbol, f.market, f.side, f.qty,
                 f.price, f.fee, f.funding, f.ts, f.source, f.strategy, f.pos_side, f.pnl, f.ct_val,
                 f.leverage, f.order_id, f.exec_type))
            if not cur.rowcount:   # 已有：补全新增字段（旧数据迁移/重算）
                self.db.execute("UPDATE fills SET pos_side=?,pnl=?,ct_val=?,leverage=?,order_id=?,exec_type=? "
                                "WHERE uid=?", (f.pos_side, f.pnl, f.ct_val, f.leverage, f.order_id,
                                                f.exec_type, f.uid()))
            n += cur.rowcount
        self.db.commit()
        return n

    def add_manual(self, **kw) -> int:
        kw.setdefault("source", "manual")
        kw.setdefault("account", "manual")
        kw.setdefault("exchange", "manual")
        return self.add_fills([Fill(**kw)])

    def import_csv(self, path) -> int:
        return self.add_fills(parse_csv(path))

    def fills(self) -> list[Fill]:
        rows = self.db.execute("SELECT account,exchange,symbol,side,qty,price,ts,fee,funding,market,source,"
                               "strategy,pos_side,pnl,ct_val,leverage,order_id,exec_type FROM fills ORDER BY ts").fetchall()
        return [Fill(*r[:11], strategy=r[11], pos_side=r[12] or "", pnl=r[13] or 0.0, ct_val=r[14] or 1.0,
                     leverage=r[15] or 1.0, order_id=r[16] or "", exec_type=r[17] or "") for r in rows]

    def add_pos_hist(self, account: str, rows: list[dict]) -> int:
        n = 0
        for r in rows:
            uid = hashlib.sha1(f"{r['exchange']}|{account}|{r['symbol']}|{r['pos_id']}|{r['open_ts']}".encode()).hexdigest()
            cur = self.db.execute(
                "INSERT OR REPLACE INTO pos_hist VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (uid, account, r["exchange"], r["symbol"], r.get("market", "swap"), r["direction"],
                 r.get("pos_side", ""), r["open_ts"], r["close_ts"], r["entry"], r["exit"], r["qty"],
                 r["pnl"], r["fee"], r["funding"], r.get("ratio", 0.0), r.get("lever", 1.0),
                 r.get("ct_val", 1.0), r.get("kind", ""), str(r.get("pos_id", ""))))
            n += 1
        self.db.execute("INSERT OR IGNORE INTO hist_accounts VALUES(?)", (account,))
        self.db.commit()
        return n

    def set_open_positions(self, account: str, keys: list[tuple]):
        self.db.execute("DELETE FROM open_pos WHERE account=?", (account,))
        for sym, ps in keys:
            self.db.execute("INSERT OR REPLACE INTO open_pos VALUES(?,?,?)", (account, sym, ps))
        self.db.commit()

    def trades(self, include_truncated: bool = False) -> list[Trade]:
        fills = self.fills()
        rows = self.db.execute("SELECT account,exchange,symbol,market,direction,pos_side,open_ts,close_ts,entry,exit,"
                               "qty,pnl,fee,funding,ratio,lever,ct_val,kind FROM pos_hist").fetchall()
        if not rows:
            return aggregate(fills)
        hist_acc = {r[0] for r in self.db.execute("SELECT account FROM hist_accounts")}
        opens = {(a, s, p) for a, s, p in self.db.execute("SELECT account,symbol,pos_side FROM open_pos")}
        trades: list[Trade] = []
        for (acc, ex, sym, mk, d, ps, o, c, en, xi, q, pnl, fee, fd, ratio, lv, cv, kind) in rows:
            trades.append(Trade(acc, ex, sym, mk, d, o, c, en, xi, q, pnl, abs(fee), fd, closed=True, pos_side=ps,
                                ct_val=cv or 1.0, leverage=lv or 1.0, ex_pnl=True, kind=kind or "", ratio=ratio or 0.0))
        by: dict[tuple, list[Trade]] = {}
        for t in trades:
            by.setdefault((t.account, t.symbol), []).append(t)
        rest: list[Fill] = []
        for f in fills:
            hit = match_trade(f, by.get((f.account, f.symbol), ()))
            if hit is not None:
                hit.fills.append(f)
            else:
                rest.append(f)
        for t in aggregate(rest):
            if t.account in hist_acc and t.market == "swap":
                alive = (t.account, t.symbol, t.pos_side) in opens or (t.account, t.symbol, "net") in opens
                if t.closed or not alive:
                    t.truncated = True
                    if not include_truncated:
                        continue
            trades.append(t)
        trades.sort(key=lambda t: t.open_ts)
        return trades

    def migrate_keys(self, old_new: dict[str, str]):
        for o, n in old_new.items():
            if o == n:
                continue
            for tb, col in (("reviews", "key"), ("notes", "key")):
                try:
                    self.db.execute(f"UPDATE OR IGNORE {tb} SET {col}=? WHERE {col}=?", (n, o))
                except sqlite3.OperationalError:
                    pass
        self.db.commit()

    def close(self):
        self.db.close()
