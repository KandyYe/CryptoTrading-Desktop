# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""资产页其余标签的纯逻辑（F19d）：账户分布、盈亏日历、策略收益、流水筛选/导出、风控、资产日报。"""
from __future__ import annotations
from ..i18n import tr

import csv
import io
import json
import time
from datetime import date, datetime, timedelta

from ..config import config_dir

DEFAULT_RISK = {"drop_pct": 5.0, "coin_pct": 60.0, "margin_rate": 150.0, "key_expire_days": 7}
RISK_FILE = "asset_risk.json"
REPORT_FILE = "asset_reports.json"


def account_distribution(service, ids=None) -> list[dict]:
    """各账户占比（按折合 USDT）。"""
    sel = set(ids) if ids is not None else None
    vals: dict[str, float] = {}
    for ln in service.lines:
        if sel is None or ln.account_id in sel:
            vals[ln.account_id] = vals.get(ln.account_id, 0.0) + ln.value_usdt
    tot = sum(vals.values()) or 1.0
    names = {a.id: a for a in service.accounts}
    rows = []
    for aid, v in sorted(vals.items(), key=lambda x: -x[1]):
        a = names.get(aid)
        rows.append({"id": aid, "name": a.name if a else aid, "exchange": a.exchange if a else "",
                     "value": v, "pct": v / tot * 100})
    return rows


def exchange_distribution(rows: list[dict]) -> list[dict]:
    d: dict[str, float] = {}
    for r in rows:
        d[r["exchange"]] = d.get(r["exchange"], 0.0) + r["value"]
    tot = sum(d.values()) or 1.0
    return [{"exchange": k, "value": v, "pct": v / tot * 100} for k, v in sorted(d.items(), key=lambda x: -x[1])]


def daily_pnl(series: list[tuple[float, float]]) -> dict[str, float]:
    """由快照序列得到 {YYYY-MM-DD: 当日盈亏}：每天最后一次快照与前一天最后一次快照之差。"""
    last: dict[str, float] = {}
    for ts, total in sorted(series):
        last[datetime.fromtimestamp(ts).strftime("%Y-%m-%d")] = total
    days = sorted(last)
    return {d: last[d] - last[p] for p, d in zip(days, days[1:])}


def month_grid(year: int, month: int, pnl: dict[str, float]) -> dict:
    """月历：weeks 为 7 列的周列表（None 表示空格），cells 含 pnl；total 为月合计。"""
    first = date(year, month, 1)
    nxt = date(year + (month == 12), month % 12 + 1, 1)
    n = (nxt - first).days
    cells = [None] * first.weekday()
    total = 0.0
    big = max([abs(v) for k, v in pnl.items() if k.startswith(f"{year:04d}-{month:02d}")] or [0.0]) or 1.0
    for i in range(1, n + 1):
        k = f"{year:04d}-{month:02d}-{i:02d}"
        v = pnl.get(k)
        if v is not None:
            total += v
        cells.append({"day": i, "pnl": v, "level": 0.0 if v is None else v / big})
    while len(cells) % 7:
        cells.append(None)
    return {"weeks": [cells[i:i + 7] for i in range(0, len(cells), 7)], "total": total}


def classify(t: str) -> str:
    t = (t or "").lower()
    if "fund" in t or "资金费" in t:
        return "funding"
    if "fee" in t or "手续费" in t:
        return "fee"
    return "pnl"


def strategy_pnl(rows: list[dict]) -> list[dict]:
    """按交易对/币种汇总已实现盈亏、手续费、资金费；行含 symbol（缺省用 asset）。"""
    d: dict[str, dict] = {}
    for r in rows:
        k = r.get("symbol") or r.get("asset")
        e = d.setdefault(k, {"symbol": k, "pnl": 0.0, "fee": 0.0, "funding": 0.0})
        e[classify(r.get("type", ""))] += float(r.get("amount", 0))
    out = list(d.values())
    for e in out:
        e["net"] = e["pnl"] + e["fee"] + e["funding"]
    return sorted(out, key=lambda e: -abs(e["net"]))


def filter_ledger(rows, account=None, asset=None, typ=None, since=None, until=None) -> list[dict]:
    def ok(r):
        return ((not account or r["account"] == account) and (not asset or r["asset"] == asset)
                and (not typ or r["type"] == typ) and (since is None or r["ts"] >= since)
                and (until is None or r["ts"] <= until))
    return [r for r in rows if ok(r)]


def paginate(rows, page: int, size: int = 20) -> tuple[list, int]:
    pages = max(1, -(-len(rows) // size))
    page = min(max(page, 1), pages)
    return rows[(page - 1) * size: page * size], pages


def ledger_csv(rows) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([tr("时间"), tr("账户"), tr("子账户"), tr("币种"), tr("类型"), tr("数量"), tr("余额")])
    for r in rows:
        w.writerow([datetime.fromtimestamp(r["ts"]).strftime("%Y-%m-%d %H:%M:%S"), r["account"],
                    r.get("sub", ""), r["asset"], r["type"], r["amount"], r["balance"]])
    return buf.getvalue()


def demo_ledger(now=None) -> list[dict]:
    now = now or time.time()
    spec = [("trade", "BTC-USDT", 120.5), ("fee", "BTC-USDT", -4.2), ("funding", "ETH-USDT-SWAP", -1.8),
            ("trade", "ETH-USDT", -35.0), ("fee", "ETH-USDT", -2.1), ("trade", "SOL-USDT", 58.0),
            ("funding", "BTC-USDT-SWAP", 3.3), ("transfer", "USDT", 500.0)]
    rows = []
    for i, (t, sym, amt) in enumerate(spec * 4):
        rows.append({"ts": now - i * 7200 - 600, "account": tr("okx:OKX主账户") if i % 2 == 0 else tr("binance:币安现货"),
                     "sub": "trading", "asset": "USDT", "symbol": sym, "type": t, "amount": amt + i * 0.1,
                     "balance": 10000 + i * 13})
    return rows


# ---- 风控 ----
def load_risk() -> dict:
    p = config_dir() / RISK_FILE
    try:
        return {**DEFAULT_RISK, **json.loads(p.read_text("utf-8"))}
    except Exception:
        return dict(DEFAULT_RISK)


def save_risk(cfgd: dict):
    (config_dir() / RISK_FILE).write_text(json.dumps(cfgd, ensure_ascii=False), "utf-8")


def evaluate_risk(service, rules=None, key_info=None) -> list[dict]:
    """返回触发的风控项 [{rule, level, msg}]。key_info: {account_id: {"withdraw":bool,"expire_ts":float}}"""
    r = {**DEFAULT_RISK, **(rules or {})}
    out = []
    total = service.total_usdt()
    last = service.db.at_or_after(time.time() - 86400 - 3600)
    if last and last[1] > 0:
        drop = (last[1] - total) / last[1] * 100
        if drop >= r["drop_pct"]:
            out.append({"rule": "drop", "level": "high", "msg": tr('总资产较 24 小时前下跌 {v0:.2f}%（阈值 {v1}%）', v0=drop, v1=r['drop_pct'])})
    for a, d in service.by_asset().items():
        if a in ("USDT", "USDC", "USD") or total <= 0:
            continue
        pct = d["value"] / total * 100
        if pct >= r["coin_pct"]:
            out.append({"rule": "coin", "level": "mid", "msg": tr('{v0} 占比 {v1:.1f}% 过高（阈值 {v2}%）', v0=a, v1=pct, v2=r['coin_pct'])})
    for k, m in (getattr(service, "margin_rates", {}) or {}).items():
        if m < r["margin_rate"]:
            out.append({"rule": "margin", "level": "high", "msg": tr('账户 {v0} 合约保证金率 {v1:.0f}% 过低（阈值 {v2}%）', v0=k, v1=m, v2=r['margin_rate'])})
    for aid, ki in (key_info or {}).items():
        if ki.get("withdraw"):
            out.append({"rule": "key_withdraw", "level": "high", "msg": tr('账户 {v0} 的 API Key 含提现权限', v0=aid)})
        exp = ki.get("expire_ts")
        if exp and exp - time.time() < r["key_expire_days"] * 86400:
            out.append({"rule": "key_expire", "level": "mid", "msg": tr('账户 {v0} 的 API Key 即将过期', v0=aid)})
    for k, e in service.errors.items():
        out.append({"rule": "conn", "level": "high", "msg": tr('账户连接失败 {v0}: {v1}', v0=k, v1=e)})
    return out


# ---- 资产日报 ----
def build_report(service, day: date | None = None) -> dict:
    """前一日汇总：期末总资产、当日盈亏、占比前三币种。"""
    day = day or (date.today() - timedelta(days=1))
    end = datetime(day.year, day.month, day.day) + timedelta(days=1)
    ser = service.db.series(end.timestamp() - 3 * 86400)
    before = [t for ts, t in ser if ts < end.timestamp() - 86400]
    upto = [t for ts, t in ser if ts < end.timestamp()]
    close = upto[-1] if upto else service.total_usdt()
    prev = before[-1] if before else close
    tot = service.total_usdt() or 1.0
    top = sorted(service.by_asset().items(), key=lambda x: -x[1]["value"])[:3]
    return {"date": day.isoformat(), "close": close, "pnl": close - prev,
            "pct": (close - prev) / prev * 100 if prev else 0.0,
            "top": [{"asset": a, "pct": d["value"] / tot * 100} for a, d in top]}


def load_reports() -> list[dict]:
    try:
        return json.loads((config_dir() / REPORT_FILE).read_text("utf-8"))
    except Exception:
        return []


def save_report(rep: dict) -> list[dict]:
    rs = [r for r in load_reports() if r["date"] != rep["date"]] + [rep]
    rs.sort(key=lambda r: r["date"], reverse=True)
    (config_dir() / REPORT_FILE).write_text(json.dumps(rs[:365], ensure_ascii=False), "utf-8")
    return rs
