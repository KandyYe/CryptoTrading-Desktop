# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""复盘成交同步（F25k）：按账户分页拉取交易所成交历史 → journal 去重入库，记录每账户游标做增量。

只读接口（成交/账单），不下单。单账户失败不影响其他账户。
"""
from __future__ import annotations
from ..i18n import tr

import asyncio
import time

from ..exchanges.private import PrivateClient, _f
from .journal import Fill, Journal

HIST_MS = 89 * 86400_000     # 首次回溯约 3 个月（OKX fills-history 只保留 3 个月，begin 超出会报参数错误）
OKX_TYPES = ("SPOT", "SWAP", "FUTURES", "MARGIN")
MAX_PAGES = 20


def account_label(a) -> str:
    return f"{a.exchange}·{a.name}" + (tr("（模拟盘）") if a.testnet else "")


class ApiError(Exception):
    """交易所返回业务错误码。"""

    def __init__(self, code, msg):
        super().__init__(f"{code} {msg}")
        self.code, self.msg = str(code), str(msg)


_OKX_CODES = {"50111": tr("Key 错误"), "50113": tr("签名错误"), "50105": tr("Passphrase 错误"), "50110": tr("IP 白名单"),
              "50101": tr("环境不匹配（实盘/模拟盘）"), "50119": tr("Key 不存在"), "50011": tr("请求过于频繁"),
              "50120": tr("权限不足"), "50030": tr("权限不足"), "50102": tr("时间戳过期（请校准电脑时间）")}


def check(ex: str, r):
    """业务错误码非 0 时抛出 ApiError（之前被静默当成空数据）。"""
    if not isinstance(r, dict):
        return r
    if ex == "okx" and str(r.get("code", "0")) != "0":
        raise ApiError(r.get("code"), r.get("msg", ""))
    if ex == "bybit" and r.get("retCode") not in (None, 0):
        raise ApiError(r.get("retCode"), r.get("retMsg", ""))
    if ex == "bitget" and str(r.get("code", "00000")) != "00000":
        raise ApiError(r.get("code"), r.get("msg", ""))
    if ex == "binance" and "code" in r and "msg" in r:
        raise ApiError(r.get("code"), r.get("msg", ""))
    return r


def explain(e: Exception) -> str:
    """失败原因：交易所错误码优先，附原始 code/msg，便于定位。"""
    if isinstance(e, ApiError):
        hint = _OKX_CODES.get(e.code, "")
        return f"{hint}（{e.code} {e.msg[:60]}）" if hint else tr('交易所返回 {v0} {v1}', v0=e.code, v1=e.msg[:60])
    m = str(e).lower()
    if "401" in m or "unauthorized" in m:
        return tr("Key 错误")
    if "403" in m or "forbidden" in m:
        return tr("权限不足")
    if isinstance(e, (asyncio.TimeoutError, TimeoutError)) or any(
            x in m for x in ("timeout", "cannot connect", "connection", "network", "dns", "proxy", "ssl")):
        return tr('网络异常（检查代理设置）：{v0} {v1}', v0=type(e).__name__, v1=str(e)[:50])
    return tr('失败：{v0} {v1}', v0=type(e).__name__, v1=str(e)[:60])


def _mk(a, symbol, side, qty, price, ts, fee, market, ext, **kw):
    return Fill(account=account_label(a), exchange=a.exchange, symbol=symbol, side=side, qty=qty, price=price,
                ts=ts, fee=abs(fee), market=market, source="exchange", ext_id=ext, **kw)


def _ps(v) -> str:
    v = str(v or "").lower()
    return v if v in ("long", "short", "net") else ""


def parse_okx(a, r, market) -> tuple[list[Fill], str]:
    rows = (r or {}).get("data", []) or []
    out = [_mk(a, d.get("instId", ""), d.get("side", ""), _f(d.get("fillSz")), _f(d.get("fillPx")),
               int(_f(d.get("ts"))), _f(d.get("fee")), "spot" if market == "SPOT" else "swap",
               f"{d.get('instId')}-{d.get('tradeId') or d.get('billId')}",
               pos_side=_ps(d.get("posSide")), pnl=_f(d.get("fillPnl")), order_id=str(d.get("ordId", "")),
               exec_type=str(d.get("execType", ""))) for d in rows]
    return out, (rows[-1].get("billId", "") if rows else "")


def parse_bybit(a, r, market) -> tuple[list[Fill], str]:
    res = (r or {}).get("result") or {}
    out = [_mk(a, d.get("symbol", ""), str(d.get("side", "")).lower(), _f(d.get("execQty")),
               _f(d.get("execPrice")), int(_f(d.get("execTime"))), _f(d.get("execFee")), market,
               d.get("execId", ""), pnl=_f(d.get("closedPnl")), order_id=str(d.get("orderId", "")))
           for d in res.get("list", [])]
    return out, res.get("nextPageCursor") or ""


def parse_bitget(a, r, market) -> tuple[list[Fill], str]:
    d0 = (r or {}).get("data") or {}
    rows = d0.get("fillList") or d0.get("fills") or (d0 if isinstance(d0, list) else [])
    out = []
    for d in rows:
        fee = sum(_f(x.get("totalFee")) for x in d.get("feeDetail", [])) if d.get("feeDetail") else _f(d.get("fee"))
        out.append(_mk(a, d.get("symbol", ""), str(d.get("side", "")).lower(), _f(d.get("baseVolume") or d.get("size")),
                       _f(d.get("price") or d.get("priceAvg")), int(_f(d.get("cTime") or d.get("ts"))), fee,
                       market, str(d.get("tradeId", "")), pos_side=_ps(d.get("posSide")), pnl=_f(d.get("profit")),
                       order_id=str(d.get("orderId", ""))))
    return out, (d0.get("endId") or "") if isinstance(d0, dict) else ""


def apply_okx_meta(fills: list[Fill], ct_vals: dict, levers: dict):
    """ct_vals {instId: 面值}；levers {(instId,posSide): [(uTime, lever)]}，成交取不早于其时间的最近一条。"""
    for f in fills:
        if f.market != "swap":
            continue
        f.ct_val = ct_vals.get(f.symbol, f.ct_val or 1.0)
        cand = sorted(levers.get((f.symbol, f.pos_side), []))
        for u, lv in cand:
            if u >= f.ts:
                f.leverage = lv
                break
        else:
            if cand:
                f.leverage = cand[-1][1]


async def enrich_okx(cli, fills: list[Fill]):
    if not any(f.market == "swap" for f in fills):
        return
    r = check("okx", await cli._get("/api/v5/public/instruments", {"instType": "SWAP"}))
    ct = {d["instId"]: _f(d.get("ctVal")) or 1.0 for d in r.get("data", [])}
    lev: dict = {}
    r = check("okx", await cli._get("/api/v5/account/positions-history", {"instType": "SWAP", "limit": "100"}))
    for d in r.get("data", []):
        lev.setdefault((d.get("instId"), _ps(d.get("posSide"))), []).append(
            (int(_f(d.get("uTime"))), _f(d.get("lever")) or 1.0))
    apply_okx_meta(fills, ct, lev)


def parse_okx_pos_hist(a, r, ct_vals=None) -> tuple[list[dict], int]:
    """positions-history → 已平仓交易行。返回 (rows, 最后一条 uTime)。

    注意：OKX 双向持仓下同一 instId+posSide 的 posId 会被反复复用（每次开平都是同一个 posId），
    所以不能按 posId 合并（之前这样做把同币种同方向的多笔交易并成一笔，盈亏全错）；一轮仓位 = (posId, cTime)。"""
    rows = (r or {}).get("data", []) or []
    out: dict = {}
    for d in rows:
        sym = d.get("instId", "")
        ps = _ps(d.get("posSide"))
        dirn = str(d.get("direction") or ps or "long").lower()
        if dirn not in ("long", "short"):
            dirn = "long" if ps != "short" else "short"
        key = (d.get("posId") or f"{sym}{ps}", sym, str(d.get("cTime")))
        fee = _f(d.get("fee"))
        row = {"exchange": a.exchange, "symbol": sym, "market": "spot" if d.get("instType") == "MARGIN" else "swap",
               "direction": dirn, "pos_side": ps, "open_ts": int(_f(d.get("cTime"))),
               "close_ts": int(_f(d.get("uTime"))), "entry": _f(d.get("openAvgPx")), "exit": _f(d.get("closeAvgPx")),
               "qty": _f(d.get("openMaxPos")) or _f(d.get("closeTotalPos")), "pnl": _f(d.get("pnl")),
               "fee": abs(fee), "funding": _f(d.get("fundingFee")), "ratio": _f(d.get("pnlRatio")),
               "lever": _f(d.get("lever")) or 1.0, "ct_val": (ct_vals or {}).get(sym, 1.0),
               "kind": str(d.get("type", "")), "pos_id": key[0]}
        # OKX 每轮仓位一条记录，部分平仓后会更新同一条（pnl/closeAvgPx 为累计值）：同一轮只保留最新的一条
        if key not in out or row["close_ts"] >= out[key]["close_ts"]:
            out[key] = row
    last = int(_f(rows[-1].get("uTime"))) if rows else 0
    return list(out.values()), last


async def fetch_okx_pos_hist(a, cli, since_ms: int, ct_vals=None) -> list[dict]:
    res: list[dict] = []
    for typ in ("SWAP", "FUTURES", "MARGIN"):
        after = ""
        for _ in range(MAX_PAGES):
            p = {"instType": typ, "limit": "100"}
            if after:
                p["after"] = after
            rows, last = parse_okx_pos_hist(a, check("okx", await cli._get("/api/v5/account/positions-history", p)),
                                            ct_vals)
            for r in rows:
                r["market"] = "spot" if typ == "MARGIN" else "swap"
            res += rows
            await asyncio.sleep(0.25)
            if not last or last < since_ms or len(rows) < 1:
                break
            after = str(last)
    return [r for r in res if r["close_ts"] >= since_ms]


async def fetch_okx_open_positions(cli) -> list[tuple]:
    r = check("okx", await cli._get("/api/v5/account/positions", {}))
    return [(d.get("instId", ""), _ps(d.get("posSide")) or "net") for d in r.get("data", [])
            if abs(_f(d.get("pos"))) > 0]


async def fetch_account_fills(a, cli: PrivateClient, since_ms: int, known_symbols=()) -> list[Fill]:
    """分页拉取 since_ms 之后的成交（分页上限 MAX_PAGES）。"""
    out: list[Fill] = []
    ex = a.exchange
    now = int(time.time() * 1000)
    if ex == "okx":
        for typ in OKX_TYPES:
            after = ""
            for _ in range(MAX_PAGES):
                p = {"instType": typ, "limit": "100", "begin": str(since_ms)}
                if after:
                    p["after"] = after
                fl, after = parse_okx(a, check("okx", await cli._get("/api/v5/trade/fills-history", p)), typ)
                out += fl
                await asyncio.sleep(0.25)   # fills-history 限速 10 次/2 秒
                if len(fl) < 100 or not after:
                    break
    elif ex == "bybit":
        for cat in ("linear", "spot"):
            start = max(since_ms, now - HIST_MS)
            while start < now:     # 7 天窗口
                end = min(start + 7 * 86400_000 - 1, now)
                cur = ""
                for _ in range(MAX_PAGES):
                    p = {"category": cat, "limit": "100", "startTime": str(start), "endTime": str(end)}
                    if cur:
                        p["cursor"] = cur
                    fl, cur = parse_bybit(a, check("bybit", await cli._get("/v5/execution/list", p)), cat)
                    out += fl
                    if not cur:
                        break
                start = end + 1
    elif ex == "bitget":
        pt = cli.bitget_product
        end_id = ""
        for _ in range(MAX_PAGES):
            p = {"productType": pt, "limit": "100", "startTime": str(max(since_ms, now - HIST_MS))}
            if end_id:
                p["idLessThan"] = end_id
            fl, end_id = parse_bitget(a, check("bitget", await cli._get("/api/v2/mix/order/fill-history", p)), "swap")
            out += fl
            if len(fl) < 100 or not end_id:
                break
        for sym in known_symbols:
            fl, _ = parse_bitget(a, await cli._get("/api/v2/spot/trade/fills",
                                                   {"symbol": sym.replace("-", ""), "limit": "100"}), "spot")
            out += fl
    elif ex == "binance":
        for sym in known_symbols:
            r = check("binance", await cli._get("/api/v3/myTrades", {"symbol": sym.replace("-", ""), "limit": "500",
                                                    "startTime": str(since_ms)}))
            for d in (r if isinstance(r, list) else []):
                out.append(_mk(a, sym, "buy" if d.get("isBuyer") else "sell", _f(d.get("qty")), _f(d.get("price")),
                               int(_f(d.get("time"))), _f(d.get("commission")), "spot", str(d.get("id"))))
    if ex == "okx":
        try:
            await enrich_okx(cli, out)
        except Exception:   # 补全面值/杠杆失败不影响同步
            pass
    return [f for f in out if f.ts >= since_ms]


async def sync_accounts(journal: Journal, accounts, client_factory=None, progress=None, timing=None) -> dict:
    """返回 {"new": N, "errors": {账户标签: 原因}, "total": 账户数}。
    progress(i, n, page)：page 为当前账户已发出的请求数；timing 为 dict，累计 net/db 毫秒。"""
    timing = timing if timing is not None else {}
    if client_factory is None:
        from ..config import cfg   # 与看盘持仓坞一致：走设置里的代理（之前漏了代理，导致同步连不上）
        client_factory = lambda a: PrivateClient(a, cfg.proxy_url())  # noqa: E731
    new, errs = 0, {}
    known: dict[str, set] = {}
    for f in journal.fills():
        known.setdefault(f.account, set()).add(f.symbol)
    for i, a in enumerate(accounts, 1):
        label = account_label(a)
        if progress:
            progress(i, len(accounts), 0)
        cur = journal.get_cursor(label)
        since = max(0, cur - 3 * 86400_000) if cur else int(time.time() * 1000) - HIST_MS
        try:
            cli = client_factory(a)
            cli.keep_session = True
            pages = [0]
            orig = cli._get

            async def counted(*args, _o=orig, _i=i, **kw):
                pages[0] += 1
                if progress:
                    progress(_i, len(accounts), pages[0])
                return await _o(*args, **kw)
            cli._get = counted
            t0 = time.perf_counter()
            fills = await fetch_account_fills(a, cli, since, sorted(known.get(label, ())))
            hist, opens = None, None
            if a.exchange == "okx":
                try:
                    ctv = {f.symbol: f.ct_val for f in fills if f.market == "swap"}
                    hist = await fetch_okx_pos_hist(a, cli, int(time.time() * 1000) - HIST_MS, ctv)
                    opens = await fetch_okx_open_positions(cli)
                except Exception as e:  # noqa: BLE001
                    errs[label] = tr("持仓历史：") + explain(e)
                    hist = None
            t1 = time.perf_counter()
            timing["net"] = timing.get("net", 0) + (t1 - t0) * 1000
            new += await asyncio.to_thread(_store, journal, fills, label, hist, opens)
            timing["db"] = timing.get("db", 0) + (time.perf_counter() - t1) * 1000
        except Exception as e:  # noqa: BLE001
            errs[label] = explain(e)
        finally:
            closer = getattr(locals().get("cli"), "aclose", None)
            if closer:
                try:
                    await closer()
                except Exception:  # noqa: BLE001
                    pass
    return {"new": new, "errors": errs, "total": len(accounts)}


def _store(journal: Journal, fills, label, hist=None, opens=None) -> int:
    from .journal import aggregate
    n = journal.add_fills(fills)
    if hist is not None:
        old = {(t.symbol, t.direction, t.open_ts): t.key for t in aggregate(
            [f for f in journal.fills() if f.account == label])}
        journal.add_pos_hist(label, hist)
        mig = {}
        for h in hist:
            for (sym, d, ots), k in old.items():
                if sym == h["symbol"] and d == h["direction"] and abs(ots - h["open_ts"]) <= 60_000:
                    mig[k] = f"{label}|{h['exchange']}|{sym}|{h['market']}|{h['open_ts']}"
        journal.migrate_keys(mig)
        if opens is not None:
            journal.set_open_positions(label, opens)
    journal.set_cursor(label, int(time.time() * 1000))
    return n


OKX_KEEP_MS = 89 * 86400_000


async def fetch_trade_fills(a, cli, trade, now_ms: int | None = None) -> tuple[list[Fill], str]:
    """单笔复盘按需拉取成交明细。返回 (成交, 提示)。超过 3 个月 OKX 改用订单归档（订单级明细）。"""
    now = now_ms or int(time.time() * 1000)
    b, e = trade.open_ts - 60_000, trade.close_ts + 60_000 if trade.close_ts else now
    typ = "SPOT" if trade.market == "spot" else "SWAP"
    try:
        if a.exchange == "okx":
            if b >= now - OKX_KEEP_MS:
                p = {"instType": typ, "instId": trade.symbol, "begin": str(b), "end": str(e), "limit": "100"}
                fl, _ = parse_okx(a, check("okx", await cli._get("/api/v5/trade/fills-history", p)), typ)
            else:
                p = {"instType": typ, "instId": trade.symbol, "begin": str(b), "end": str(e), "limit": "100"}
                r = check("okx", await cli._get("/api/v5/trade/orders-history-archive", p))
                fl = []
                for d in (r or {}).get("data", []) or []:
                    q = _f(d.get("accFillSz"))
                    if q <= 0:
                        continue
                    fl.append(_mk(a, d.get("instId", ""), d.get("side", ""), q, _f(d.get("avgPx")),
                                  int(_f(d.get("uTime") or d.get("cTime"))), _f(d.get("fee")), trade.market,
                                  "arc" + str(d.get("ordId", "")), pos_side=_ps(d.get("posSide"))))
        else:
            fl = [f for f in await fetch_account_fills(a, cli, b) if b <= f.ts <= e and f.symbol == trade.symbol]
    except Exception as ex:   # noqa: BLE001
        return [], tr('拉取失败：{v0}', v0=ex)
    fl = [f for f in fl if f.symbol == trade.symbol]
    if not fl:
        return [], tr("交易所只保留近 3 个月成交明细")
    return fl, ""
