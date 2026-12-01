# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""F24c：单笔复盘笔记（表单字段持久化）与 K 线周期选择。存于 journal.sqlite 的 notes 表。"""
from __future__ import annotations
from ..i18n import tr

import json
from dataclasses import asdict, dataclass, field

from .datahub import PERIOD_MS

DEFAULT_ERRORS = [tr("追涨杀跌"), tr("未设止损"), tr("仓位过重"), tr("过早离场"), tr("扛单不止损"), tr("逆势交易"), tr("频繁交易"), tr("情绪化下单")]
REASON_TAGS = [tr("突破"), tr("回踩"), tr("趋势跟随"), tr("抄底"), tr("消息面"), tr("策略信号"), tr("网格/DCA")]
EMOTION_TAGS = [tr("冷静"), tr("贪婪"), tr("恐惧"), tr("犹豫"), tr("愤怒"), tr("兴奋")]
ENVIRONMENTS = ["", tr("上涨趋势"), tr("下跌趋势"), tr("震荡"), tr("高波动"), tr("低波动")]


@dataclass
class ReviewNote:
    reasons: list = field(default_factory=list)
    plan_entry: float = 0.0
    plan_stop: float = 0.0
    plan_take: float = 0.0
    plan_size: float = 0.0
    followed_plan: int = -1  # -1 未填 0 否 1 是
    exec_score: int = 0
    result_score: int = 0
    emotions: list = field(default_factory=list)
    errors: list = field(default_factory=list)
    env: str = ""
    notes: str = ""
    images: list = field(default_factory=list)

    def is_empty(self) -> bool:
        return self == ReviewNote()


def pick_period(duration_ms: int) -> str:
    """按持仓时长自动选周期，使整段约 30~200 根。"""
    for p in ("1m", "5m", "15m", "1h", "4h", "1d"):
        if duration_ms / PERIOD_MS[p] <= 60:
            return p
    return "1d"


def ensure_table(j):
    j.db.execute("CREATE TABLE IF NOT EXISTS notes(key TEXT PRIMARY KEY, data TEXT)")
    j.db.commit()


def save_note(j, key: str, note: ReviewNote):
    ensure_table(j)
    j.db.execute("INSERT OR REPLACE INTO notes VALUES(?,?)", (key, json.dumps(asdict(note), ensure_ascii=False)))
    j.db.commit()


def load_note(j, key: str) -> ReviewNote:
    ensure_table(j)
    r = j.db.execute("SELECT data FROM notes WHERE key=?", (key,)).fetchone()
    if not r:
        return ReviewNote()
    d = json.loads(r[0])
    return ReviewNote(**{k: v for k, v in d.items() if k in ReviewNote.__dataclass_fields__})


def custom_errors(j) -> list:
    ensure_table(j)
    r = j.db.execute("SELECT data FROM notes WHERE key='__errors__'").fetchone()
    return json.loads(r[0]) if r else list(DEFAULT_ERRORS)


def save_errors(j, errs: list):
    ensure_table(j)
    j.db.execute("INSERT OR REPLACE INTO notes VALUES('__errors__',?)", (json.dumps(errs, ensure_ascii=False),))
    j.db.commit()


def load_all_notes(j) -> dict:
    """一次 SELECT 取全部笔记 {trade_key: ReviewNote}（不含 __errors__），避免逐笔查库。"""
    ensure_table(j)
    out = {}
    for k, data in j.db.execute("SELECT key,data FROM notes"):
        if k.startswith("__"):
            continue
        try:
            d = json.loads(data)
            n = ReviewNote(**{a: b for a, b in d.items() if a in ReviewNote.__dataclass_fields__})
        except Exception:  # noqa: BLE001
            continue
        if not n.is_empty():
            out[k] = n
    return out
