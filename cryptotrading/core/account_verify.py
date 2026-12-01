# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""添加账户时用只读接口验证 API Key，并探测权限（读取/交易/提现）。"""
from __future__ import annotations
from ..i18n import tr

from dataclasses import dataclass, field

from .accounts import Account


@dataclass
class VerifyResult:
    ok: bool
    reason: str = ""
    perms: list[str] = field(default_factory=list)
    warning: str = ""


def _err_of(ex: str, r) -> tuple[str, str]:
    """返回 (code, msg)；成功返回 ("", "")。"""
    if not isinstance(r, dict):
        return "bad", tr("返回格式异常")
    if ex in ("okx", "bitget"):
        c = str(r.get("code", ""))
        return ("", "") if c in ("0", "00000") else (c, str(r.get("msg", "")))
    if ex == "bybit":
        c = r.get("retCode", 0)
        return ("", "") if c == 0 else (str(c), str(r.get("retMsg", "")))
    c = r.get("code")
    return ("", "") if c in (None, 200) and "msg" not in r else (str(c), str(r.get("msg", "")))


def explain(ex: str, code: str, msg: str, testnet: bool) -> str:
    m = msg.lower()
    env = tr("模拟盘/测试网") if testnet else tr("实盘")
    if code in ("50111", "50112", "50113") or "api key" in m and "invalid" in m or code in ("-2014", "10003", "40006", "40012"):
        if code == "50113" or "passphrase" in m or code in ("40012", "40013"):
            return tr("Passphrase 错误")
        return tr('API Key 或 Secret 错误（当前选择环境：{v0}，请确认环境与 Key 类型一致）', v0=env)
    if code in ("50113", "40012", "40013") or "passphrase" in m:
        return tr("Passphrase 错误")
    if code in ("50110", "-2015", "10010") or "ip" in m and ("whitelist" in m or "not" in m):
        return tr("IP 白名单限制或权限不足：请把本机出口 IP 加入白名单，或确认 Key 已开启读取权限")
    if code in ("50101", "40099", "-2008", "10004") or "environment" in m or "simulated" in m:
        return tr('环境不匹配：该 Key 不属于{v0}，请切换“测试网/模拟盘”开关', v0=env)
    if code in ("50004", "50005", "10002", "-1021") or "timestamp" in m:
        return tr("本机时间与交易所相差过大，请校准系统时间")
    return tr('交易所返回错误 {v0}：{v1}', v0=code, v1=msg) if (code or msg) else tr("未知错误")


async def verify_account(acc: Account, client=None, proxy: str | None = None) -> VerifyResult:
    """client 可注入（需有 fetch_balances、_get）；默认 PrivateClient。"""
    from ..exchanges.private import PrivateClient
    cli = client or PrivateClient(acc, proxy)
    ex = acc.exchange
    path, params, base = {
        "okx": ("/api/v5/account/balance", None, None),
        "binance": ("/api/v3/account", None, None),
        "bybit": ("/v5/account/wallet-balance", {"accountType": "UNIFIED"}, None),
        "bitget": ("/api/v2/mix/account/accounts", {"productType": cli.bitget_product}, None),
    }[ex]
    try:
        r = await cli._get(path, params)
    except Exception as e:  # noqa: BLE001
        return VerifyResult(False, tr('网络错误：{v0} {v1}', v0=type(e).__name__, v1=e).strip())
    code, msg = _err_of(ex, r)
    if code:
        return VerifyResult(False, explain(ex, code, msg, acc.testnet))
    perms, warn = [tr("读取")], ""
    try:
        perms, warn = await _perms(cli, ex)
    except Exception:  # noqa: BLE001
        pass
    return VerifyResult(True, "", perms, warn)


async def _perms(cli, ex: str) -> tuple[list[str], str]:
    perms = [tr("读取")]
    if ex == "okx":
        r = await cli._get("/api/v5/account/config")
        p = str((r.get("data") or [{}])[0].get("perm", ""))
        if "trade" in p:
            perms.append(tr("交易"))
        if "withdraw" in p:
            perms.append(tr("提现"))
    elif ex == "binance":
        r = await cli._get("/sapi/v1/account/apiRestrictions")
        if r.get("enableSpotAndMarginTrading") or r.get("enableFutures"):
            perms.append(tr("交易"))
        if r.get("enableWithdrawals"):
            perms.append(tr("提现"))
    elif ex == "bybit":
        r = await cli._get("/v5/user/query-api")
        pm = (r.get("result") or {}).get("permissions") or {}
        if any(pm.get(k) for k in ("ContractTrade", "Spot", "Derivatives", "Options")):
            perms.append(tr("交易"))
        if any("Withdraw" in k for k in (pm.get("Wallet") or [])):
            perms.append(tr("提现"))
    else:
        perms.append(tr("交易"))  # Bitget 无权限查询接口：默认按交易处理
    warn = tr("该 Key 具有提现权限，存在资金风险，建议关闭提现权限") if tr("提现") in perms else ""
    return perms, warn
