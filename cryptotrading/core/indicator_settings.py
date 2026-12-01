# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""F17p 指标参数设置：参数模型、校验、持久化（config_dir()/indicators.json，全局一份）。

结构（每个指标一项）：
    {"params": {...}, "lines": [...], "width": 1.2}
- 多线指标（MA/EMA/RSI）：params 为空，lines = [{"period": 5, "color": "#f59e0b", "visible": true}, ...]，可增删
- 固定线指标（BOLL/MACD/KDJ）：params 为周期/倍数等，lines = [{"key": "MID", "color": ..., "visible": true}, ...]

所有看盘页（含多图各格）共用 settings() 返回的同一实例；修改后调用 update()/reset()，
会保存文件并通知 subscribe() 注册的回调（弱引用，控件销毁后自动失效）。"""
from __future__ import annotations
from ..i18n import tr

import copy
import json
import re
import weakref
from pathlib import Path

from ..config.config import config_dir

PALETTE = ["#f59e0b", "#3b82f6", "#a855f7", "#10b981", "#ec4899", "#06b6d4", "#ef4444", "#84cc16"]

MAIN_KEYS = ["MA", "EMA", "BOLL", "VEGAS", "DC"]
SUB_KEYS = ["MACD", "RSI", "KDJ"]
ALL_KEYS = MAIN_KEYS + SUB_KEYS
LIST_KEYS = {"MA", "EMA", "RSI"}   # 多条周期、可增删
MAX_LINES = 8
PERIOD_RANGE = (1, 500)
MULT_RANGE = (0.1, 10.0)
WIDTH_RANGE = (0.5, 5.0)

ALPHA_RANGE = (0.0, 1.0)
VEGAS_RANGE = (1, 1000)
# 固定线指标的参数：(键, 中文名, 类型, 下限, 上限)；类型 bool 为开关，"alpha" 为 0–1 透明度
PARAM_SPECS = {
    "BOLL": [("period", tr("周期"), int, *PERIOD_RANGE), ("mult", tr("倍数"), float, *MULT_RANGE)],
    "MACD": [("fast", tr("快线周期"), int, *PERIOD_RANGE), ("slow", tr("慢线周期"), int, *PERIOD_RANGE),
             ("signal", tr("信号周期"), int, *PERIOD_RANGE)],
    "KDJ": [("n", tr("RSV 周期"), int, *PERIOD_RANGE), ("m1", tr("K 平滑"), int, *PERIOD_RANGE),
            ("m2", tr("D 平滑"), int, *PERIOD_RANGE)],
    "VEGAS": [("filter", tr("过滤线 EMA"), int, *VEGAS_RANGE), ("t1a", tr("隧道1 EMA 快"), int, *VEGAS_RANGE),
              ("t1b", tr("隧道1 EMA 慢"), int, *VEGAS_RANGE), ("tunnel2", tr("启用第二隧道"), bool, 0, 1),
              ("t2a", tr("隧道2 EMA 快"), int, *VEGAS_RANGE), ("t2b", tr("隧道2 EMA 慢"), int, *VEGAS_RANGE),
              ("alpha", tr("填充透明度"), "alpha", *ALPHA_RANGE)],
    "DC": [("period", tr("周期 N"), int, *PERIOD_RANGE), ("alpha", tr("填充透明度"), "alpha", *ALPHA_RANGE)],
}
NAMES = {"VEGAS": "Vegas", "DC": "DC"}   # 图例/菜单显示名，其余与键相同
TITLES = {"MA": tr("MA 移动平均线"), "EMA": tr("EMA 指数移动平均"), "BOLL": tr("BOLL 布林带"),
          "VEGAS": tr("Vegas 维加斯通道"), "DC": tr("唐奇安通道 Donchian"),
          "MACD": tr("MACD 指数平滑异同"), "RSI": tr("RSI 相对强弱"), "KDJ": tr("KDJ 随机指标")}
LINE_NAMES = {"FILTER": tr("过滤线"), "T1A": tr("隧道1 快线"), "T1B": tr("隧道1 慢线"), "T2A": tr("隧道2 快线"),
              "T2B": tr("隧道2 慢线"), "UPPER": tr("上轨"), "LOWER": tr("下轨"), "MID": tr("中轨"), "UP": tr("上轨"),
              "LOW": tr("下轨"), "DIF": "DIF", "DEA": "DEA", "K": "K", "D": "D", "J": "J"}


def display_name(key: str) -> str:
    return NAMES.get(key, key)


def _lines(periods):
    return [{"period": p, "color": PALETTE[i % len(PALETTE)], "visible": True} for i, p in enumerate(periods)]


def _fixed(keys):
    return [{"key": k, "color": PALETTE[i % len(PALETTE)], "visible": True} for i, k in enumerate(keys)]


DEFAULTS: dict[str, dict] = {
    "MA": {"params": {}, "lines": _lines([5, 10, 20, 30, 60]), "width": 1.2},
    "EMA": {"params": {}, "lines": _lines([12, 26]), "width": 1.2},
    "BOLL": {"params": {"period": 20, "mult": 2.0}, "lines": _fixed(["MID", "UP", "LOW"]), "width": 1.2},
    "VEGAS": {"params": {"filter": 12, "t1a": 144, "t1b": 169, "tunnel2": False, "t2a": 576, "t2b": 676,
                         "alpha": 0.15},
              "lines": [{"key": "FILTER", "color": "#f59e0b", "visible": True},
                        {"key": "T1A", "color": "#10b981", "visible": True},
                        {"key": "T1B", "color": "#059669", "visible": True},
                        {"key": "T2A", "color": "#a855f7", "visible": True},
                        {"key": "T2B", "color": "#7c3aed", "visible": True}], "width": 1.2},
    "DC": {"params": {"period": 20, "alpha": 0.12},
           "lines": [{"key": "UPPER", "color": "#3b82f6", "visible": True},
                     {"key": "MID", "color": "#9ca3af", "visible": True},
                     {"key": "LOWER", "color": "#3b82f6", "visible": True}], "width": 1.2},
    "MACD": {"params": {"fast": 12, "slow": 26, "signal": 9}, "lines": _fixed(["DIF", "DEA"]), "width": 1.2},
    "RSI": {"params": {}, "lines": _lines([6, 12, 24]), "width": 1.2},
    "KDJ": {"params": {"n": 9, "m1": 3, "m2": 3}, "lines": _fixed(["K", "D", "J"]), "width": 1.2},
}

_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def defaults(key: str | None = None):
    return copy.deepcopy(DEFAULTS[key] if key else DEFAULTS)


def _num(v, lo, hi, kind, label):
    try:
        if isinstance(v, bool):
            raise ValueError
        if kind is int:
            if isinstance(v, float) and not v.is_integer():
                raise ValueError
            if isinstance(v, str) and not v.strip().lstrip("+").isdigit():
                raise ValueError
            x = int(v)
        else:
            x = float(v)
    except (TypeError, ValueError):
        raise ValueError(tr('{v0}必须是{v1}', v0=label, v1='正整数' if kind is int else '正数'))
    if not (lo <= x <= hi) or x != x:
        raise ValueError(tr('{v0}须在 {v1:g}–{v2:g} 之间', v0=label, v1=lo, v2=hi))
    return x


def validate(key: str, cfg: dict) -> dict:
    """校验并规范化一个指标的配置，非法时抛 ValueError（中文提示）。"""
    if key not in DEFAULTS:
        raise ValueError(tr('未知指标 {v0}', v0=key))
    if not isinstance(cfg, dict):
        raise ValueError(tr("配置格式错误"))
    out = {"params": {}, "lines": [], "width": round(_num(cfg.get("width", 1.2), *WIDTH_RANGE, float, tr("线宽")), 2)}
    lines = cfg.get("lines")
    if not isinstance(lines, list):
        raise ValueError(tr("线条配置格式错误"))
    for ln in lines:
        if not isinstance(ln, dict):
            raise ValueError(tr("线条配置格式错误"))
        color = str(ln.get("color", ""))
        if not _HEX.match(color):
            raise ValueError(tr('颜色 {v0!r} 不是 #RRGGBB 格式', v0=color))
        item = {"color": color.lower(), "visible": bool(ln.get("visible", True))}
        if key in LIST_KEYS:
            item = {"period": _num(ln.get("period"), *PERIOD_RANGE, int, tr("周期")), **item}
        else:
            item = {"key": str(ln.get("key")), **item}
        out["lines"].append(item)
    if key in LIST_KEYS:
        if not 1 <= len(out["lines"]) <= MAX_LINES:
            raise ValueError(tr('{v0} 至少 1 条、最多 {v1} 条', v0=key, v1=MAX_LINES))
    else:
        want = [x["key"] for x in DEFAULTS[key]["lines"]]
        if [x["key"] for x in out["lines"]] != want:
            raise ValueError(tr('{v0} 线条应为 {v1}', v0=key, v1='/'.join(want)))
        params = cfg.get("params") or {}
        for pk, label, kind, lo, hi in PARAM_SPECS[key]:
            v = params.get(pk)
            if kind is bool:
                if not isinstance(v, bool):
                    raise ValueError(tr('{v0}必须是开/关', v0=label))
                out["params"][pk] = v
            elif kind == "alpha":
                out["params"][pk] = round(_num(v, lo, hi, float, label), 3)
            else:
                v = _num(v, lo, hi, kind, label)
                out["params"][pk] = round(v, 4) if kind is float else v
        if key == "MACD" and out["params"]["fast"] >= out["params"]["slow"]:
            raise ValueError(tr("快线周期必须小于慢线周期"))
    return out


def label(key: str, cfg: dict) -> str:
    """图例标题，带参数：MA(5,10,20) / BOLL(20,2) / MACD(12,26,9)。"""
    p = cfg["params"]
    if key in LIST_KEYS:
        ps = [x["period"] for x in cfg["lines"] if x.get("visible", True)]
    elif key == "VEGAS":
        ps = [p["filter"], p["t1a"], p["t1b"]] + ([p["t2a"], p["t2b"]] if p["tunnel2"] else [])
    else:
        ps = [p[pk] for pk, _, kind, _, _ in PARAM_SPECS[key] if kind in (int, float)]
    return f"{display_name(key)}({','.join(f'{v:g}' for v in ps)})"


class IndicatorSettings:
    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else config_dir() / "indicators.json"
        self.data = defaults()
        self._subs: list = []
        self.load()

    def load(self):
        self.data = defaults()
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return self
        if isinstance(raw, dict):
            for k in ALL_KEYS:
                if k in raw:
                    try:
                        self.data[k] = validate(k, raw[k])
                    except ValueError:
                        pass   # 单项损坏回退默认，不影响其他指标
        return self

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")

    def get(self, key: str) -> dict:
        return copy.deepcopy(self.data[key])

    def __getitem__(self, key: str) -> dict:
        return self.data[key]

    def label(self, key: str) -> str:
        return label(key, self.data[key])

    def update(self, key: str, cfg: dict):
        """校验通过才写入（非法抛 ValueError，原配置不变），保存并通知所有图表。"""
        self.data[key] = validate(key, cfg)
        self.save()
        self._notify(key)

    def reset(self, key: str | None = None):
        if key:
            self.data[key] = defaults(key)
        else:
            self.data = defaults()
        self.save()
        self._notify(key)

    # ---- 变更通知 ----
    def subscribe(self, cb):
        ref = weakref.WeakMethod(cb) if hasattr(cb, "__self__") else (lambda cb=cb: cb)
        self._subs.append(ref)

    def _notify(self, key):
        alive = []
        for ref in self._subs:
            cb = ref()
            if cb is None:
                continue
            try:
                cb(key)
            except RuntimeError:   # Qt 对象已销毁
                continue
            alive.append(ref)
        self._subs = alive


_INSTANCE: IndicatorSettings | None = None


def settings() -> IndicatorSettings:
    """全局唯一实例（看盘页与多图页共用）。配置目录变化（如测试切换 CRYPTOTRADING_HOME）时重新加载。"""
    global _INSTANCE
    p = config_dir() / "indicators.json"
    if _INSTANCE is None or _INSTANCE.path != p:
        old = _INSTANCE._subs if _INSTANCE else []
        _INSTANCE = IndicatorSettings(p)
        _INSTANCE._subs = old
    return _INSTANCE
