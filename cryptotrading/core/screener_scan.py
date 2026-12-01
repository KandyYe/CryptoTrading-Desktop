# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""选币定时扫描（F22d）：去重判断、通知文案、扫描配置持久化。

“新入选”= 本次入选、且上一次扫描未入选、且 cooldown 内没推送过的币。状态按方案 id 分别保存在
CRYPTOTRADING_HOME/screener_scan_state.json；扫描配置在 screener_scan.json（含被扫描方案的完整快照）。
扫描由应用内定时器驱动（应用运行期间有效），推送走通知中心（Telegram / 钉钉 / 微信，含间隔合并）。
"""
from __future__ import annotations
from ..i18n import tr

import json
import time
from dataclasses import dataclass, field
from pathlib import Path

from ..config import config_dir
from .screener import Hit, Scheme

INTERVALS = {15: tr("每 15 分钟"), 60: tr("每 1 小时")}
DISCLAIMER = tr("仅为行情条件提示，不构成投资建议。")


@dataclass
class ScanConfig:
    enabled: bool = False
    interval_min: int = 60
    scheme: dict | None = None            # Scheme.to_dict() 快照

    def scheme_obj(self) -> Scheme | None:
        return Scheme.from_dict(self.scheme) if self.scheme else None


class ScanStore:
    def __init__(self, cfg_path: Path | None = None, state_path: Path | None = None):
        d = Path(config_dir())
        self.cfg_path = Path(cfg_path) if cfg_path else d / "screener_scan.json"
        self.state_path = Path(state_path) if state_path else d / "screener_scan_state.json"
        self.config = self._load_cfg()
        self.state: dict = self._read(self.state_path, {})

    @staticmethod
    def _read(p: Path, default):
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return default

    @staticmethod
    def _write(p: Path, data):
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(p)

    def _load_cfg(self) -> ScanConfig:
        d = self._read(self.cfg_path, {})
        try:
            iv = int(d.get("interval_min", 60))
            return ScanConfig(bool(d.get("enabled", False)), iv if iv in INTERVALS else 60, d.get("scheme"))
        except (TypeError, ValueError):
            return ScanConfig()

    def save_config(self, enabled: bool | None = None, interval_min: int | None = None, scheme: Scheme | None = None):
        c = self.config
        if enabled is not None:
            c.enabled = enabled
        if interval_min in INTERVALS:
            c.interval_min = interval_min
        if scheme is not None:
            c.scheme = scheme.to_dict()
        self._write(self.cfg_path, {"enabled": c.enabled, "interval_min": c.interval_min, "scheme": c.scheme})

    def diff_new(self, scheme_id: str, hits: list[Hit], now: float | None = None, cooldown_h: float = 24.0) -> list[Hit]:
        """返回需要推送的新入选币，并更新状态（上次入选集合 + 推送时间）。"""
        now = now if now is not None else time.time()
        st = self.state.setdefault(scheme_id, {"last": [], "notified": {}})
        prev = set(st.get("last", []))
        notified: dict = st.setdefault("notified", {})
        new = []
        for h in hits:
            if h.symbol in prev:
                continue
            if now - float(notified.get(h.symbol, 0)) < cooldown_h * 3600:
                continue
            new.append(h)
            notified[h.symbol] = now
        st["last"] = [h.symbol for h in hits]
        for k in [k for k, t in notified.items() if now - float(t) > 7 * 86400]:     # 清理一周前的记录
            notified.pop(k)
        self._write(self.state_path, self.state)
        return new


def format_message(scheme: Scheme, new_hits: list[Hit], exchange: str | None = None, limit: int = 10) -> tuple[str, str]:
    """(标题, 正文)。最多列 limit 个，其余用“等 N 个”概括。"""
    ex = (exchange or scheme.exchange).upper()
    mk = tr("永续") if scheme.market == "swap" else tr("现货")
    title = tr('选币提醒 · {v0}', v0=scheme.name)
    lines = [tr('{v0} {v1}：{v2} 个新入选', v0=ex, v1=mk, v2=len(new_hits))]
    for h in new_hits[:limit]:
        sym = h.symbol.replace("/SWAP", "")
        lines.append(tr('{v0} 价 {v1:g} ({v2:+.2f}%) 得分 {v3:.0f}', v0=sym, v1=h.price, v2=h.change24, v3=h.score))
    if len(new_hits) > limit:
        lines.append(tr('…等 {v0} 个', v0=len(new_hits) - limit))
    lines.append(DISCLAIMER)
    return title, "\n".join(lines)
