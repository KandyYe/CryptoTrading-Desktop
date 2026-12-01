# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""F24e：复盘提醒、每周小结（经通知中心）、CSV / Markdown / PDF 导出。"""
from __future__ import annotations
from ..i18n import tr

import csv
import html
import json
import time
from datetime import datetime, timedelta

from ..config import config_dir
from . import journal_stats as JS
from .journal import Trade

CSV_HEADERS = [tr("开仓时间"), tr("平仓时间"), tr("账户"), tr("交易所"), tr("币种"), tr("方向"), tr("来源"), tr("策略"), tr("开仓均价"), tr("平仓均价"),
               tr("盈亏(净)"), tr("手续费"), tr("资金费"), tr("收益率%"), "R", tr("复盘状态"), tr("标签")]


def _ts(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000).strftime("%Y-%m-%d %H:%M") if ms else ""


def _reviewed(t: Trade, reviews: dict) -> bool:
    return bool(reviews.get(t.key, (False, []))[0])


def rows(trades: list[Trade], reviews: dict | None = None) -> list[list]:
    reviews = reviews or {}
    out = []
    for t in sorted(trades, key=lambda x: x.open_ts):
        r = t.r_multiple
        rv = reviews.get(t.key, (False, []))
        out.append([_ts(t.open_ts), _ts(t.close_ts), t.account, t.exchange, t.symbol,
                    tr("多") if t.direction == "long" else tr("空"), t.source, t.strategy,
                    f"{t.entry_avg:g}", f"{t.exit_avg:g}", f"{t.net_pnl:.4f}", f"{t.fee:.4f}", f"{t.funding:.4f}",
                    f"{t.return_pct:.2f}", "" if r is None else f"{r:.2f}",
                    tr("已复盘") if rv[0] else tr("未复盘"), " ".join(rv[1])])
    return out


def export_csv(trades, path, reviews=None) -> int:
    data = rows(trades, reviews)
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(CSV_HEADERS)
        w.writerows(data)
    return len(data)


def summary_lines(trades, reviews=None, title=tr("复盘报告")) -> list[str]:
    reviews = reviews or {}
    s = JS.summarize(trades, reviews)
    pf = f"{s.profit_factor:.2f}" if s.profit_factor else "--"
    po = f"{s.payoff:.2f}" if s.payoff else "--"
    return [tr('总盈亏：{v0:+,.2f}', v0=s.total_pnl), tr('已平仓：{v0} 笔（盈利 {v1}，亏损 {v2}）', v0=s.count, v1=s.wins, v2=s.count - s.wins),
            tr('胜率：{v0:.1f}%', v0=s.win_rate), tr('盈亏比：{v0}，利润因子：{v1}', v0=po, v1=pf), tr('期望值：{v0:+,.2f}', v0=s.expectancy),
            tr('最大回撤：{v0:,.2f}', v0=s.max_drawdown), tr('待复盘：{v0} 笔', v0=s.pending)]


def export_markdown(trades, path, reviews=None, title=tr("复盘报告")) -> str:
    data = rows(trades, reviews)
    md = [f"# {title}", "", tr('生成时间：{v0:%Y-%m-%d %H:%M}', v0=datetime.now()), ""]
    md += [f"- {x}" for x in summary_lines(trades, reviews)]
    md += ["", tr("## 交易明细"), "", "| " + " | ".join(CSV_HEADERS) + " |", "|" + "---|" * len(CSV_HEADERS)]
    md += ["| " + " | ".join(str(c).replace("|", "/") for c in r) + " |" for r in data]
    text = "\n".join(md) + "\n"
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return text


def report_html(trades, reviews=None, title=tr("复盘报告")) -> str:
    data = rows(trades, reviews)
    cols = [0, 4, 5, 10, 14, 15]
    th = "".join(f"<th>{CSV_HEADERS[i]}</th>" for i in cols)
    body = "".join("<tr>" + "".join(f"<td>{html.escape(str(r[i]))}</td>" for i in cols) + "</tr>" for r in data)
    li = "".join(f"<li>{html.escape(x)}</li>" for x in summary_lines(trades, reviews))
    return (tr("<h2>{v0}</h2><p>生成时间：{v1:%Y-%m-%d %H:%M}</p><ul>{v2}</ul><table border='1' cellspacing='0' cellpadding='3' width='100%'><tr>{v3}</tr>{v4}</table>", v0=html.escape(title), v1=datetime.now(), v2=li, v3=th, v4=body))


def export_pdf(trades, path, reviews=None, title=tr("复盘报告")) -> bool:
    from PySide6.QtGui import QPageSize, QPdfWriter, QTextDocument
    w = QPdfWriter(str(path))
    w.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    doc = QTextDocument()
    doc.setHtml(report_html(trades, reviews, title))
    doc.print_(w)
    return True


# ---- 提醒与每周小结 ----
def _state_path():
    return config_dir() / "review_remind.json"


def load_settings() -> dict:
    d = {"remind_on_close": True, "weekly_on": True, "last_weekly": 0, "seen": []}
    try:
        d.update(json.loads(_state_path().read_text("utf-8")))
    except Exception:  # noqa: BLE001
        pass
    return d


def save_settings(d: dict):
    p = _state_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(d, ensure_ascii=False), "utf-8")


def due_reminders(trades, reviews=None, settings=None) -> list[Trade]:
    """新平仓且未复盘、未提醒过的交易（开关关闭则空）；返回后标记已提醒。"""
    st = settings if settings is not None else load_settings()
    if not st.get("remind_on_close", True):
        return []
    seen = set(st.get("seen", []))
    out = [t for t in trades if t.closed and not _reviewed(t, reviews or {}) and t.key not in seen]
    if settings is None:
        st["seen"] = sorted(seen | {t.key for t in out})[-2000:]
        save_settings(st)
    return out


def weekly_text(trades, reviews=None, now=None) -> tuple[str, str]:
    now = now or datetime.now()
    start = now - timedelta(days=7)
    sel = [t for t in trades if t.closed and start.timestamp() * 1000 <= t.close_ts <= now.timestamp() * 1000]
    title = tr('每周交易小结 {v0:%m/%d}–{v1:%m/%d}', v0=start, v1=now)
    if not sel:
        return title, tr("本周没有已平仓交易。")
    best = max(sel, key=lambda t: t.net_pnl)
    worst = min(sel, key=lambda t: t.net_pnl)
    lines = summary_lines(sel, reviews)
    lines.append(tr('最佳：{v0} {v1:+,.2f}；最差：{v2} {v3:+,.2f}', v0=best.symbol, v1=best.net_pnl, v2=worst.symbol, v3=worst.net_pnl))
    return title, "\n".join(lines)


def send_weekly_if_due(trades, reviews=None, send=None, now=None, force=False) -> bool:
    st = load_settings()
    now = now or datetime.now()
    if not force and (not st.get("weekly_on", True) or now.timestamp() - st.get("last_weekly", 0) < 7 * 86400):
        return False
    title, text = weekly_text(trades, reviews, now)
    if send is None:
        from .notify_center import send_notification as send
    send(title, text, "info", "daily_report")
    st["last_weekly"] = now.timestamp()
    save_settings(st)
    return True
