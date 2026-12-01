# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""F20f 指标策略：用已有指标可视化配置开平仓条件（交叉/阈值/与或组合），或写受限 Python 脚本。

- 条件 Cond：左右两侧各为 指标线 / 价格 / 常数，运算符 上穿、下穿、大于、小于。
- 规则组 Group：and / or 组合若干条件；入场组、出场组各一个，另有止盈止损 %。
- 回测在“信号出现的下一根 K 线开盘价”成交（避免未来函数），含手续费，输出收益率、胜率、最大回撤、资金曲线与买卖信号。
- 脚本策略：定义 ``on_bar(ctx)`` 返回 "buy" / "sell" / None；受限命名空间（无 import、无 while、无下划线属性），
  ctx 只暴露截至当前 K 线的数据，指标函数同样只返回到当前根为止。
- 收益只来自本地回测，不代表实盘；运行仅限纸面（实盘网关尚未接入，拒绝）。
"""
from __future__ import annotations
from ...i18n import tr

import ast
import json
import time
from dataclasses import dataclass, field, asdict
from pathlib import Path

import numpy as np

from .. import indicators as ind

DISCLAIMER = tr("回测与历史收益不代表实盘结果；指标策略在震荡行情中容易频繁止损")
FEE = 0.0005

# 指标目录：名称 -> (显示名, 默认参数, 线名列表)
INDICATORS: dict[str, dict] = {
    "PRICE": {"title": tr("价格"), "params": {}, "lines": ["close", "open", "high", "low"]},
    "MA": {"title": tr("MA 均线"), "params": {"n": 20}, "lines": ["MA"]},
    "EMA": {"title": tr("EMA 均线"), "params": {"n": 20}, "lines": ["EMA"]},
    "MACD": {"title": "MACD", "params": {"fast": 12, "slow": 26, "signal": 9}, "lines": ["DIF", "DEA", "HIST"]},
    "RSI": {"title": "RSI", "params": {"n": 14}, "lines": ["RSI"]},
    "KDJ": {"title": "KDJ", "params": {"n": 9}, "lines": ["K", "D", "J"]},
    "BOLL": {"title": tr("布林带"), "params": {"n": 20, "k": 2.0}, "lines": ["UP", "MID", "LOW"]},
    "VEGAS": {"title": tr("维加斯通道"), "params": {}, "lines": ["FILTER", "T1A", "T1B"]},
    "DONCHIAN": {"title": tr("唐奇安通道"), "params": {"n": 20}, "lines": ["UP", "MID", "LOW"]},
}
OPS = {"cross_up": tr("上穿"), "cross_down": tr("下穿"), "gt": tr("大于"), "lt": tr("小于")}
LOGICS = {"and": tr("且（全部满足）"), "or": tr("或（任一满足）")}


# ------------------------------------------------------------------ 指标计算
class Series:
    """一份 K 线的指标缓存，按 (指标, 参数) 计算一次全量数组。指标均为因果计算，截取到第 i 根不含未来数据。"""

    def __init__(self, candles):
        self.n = len(candles)
        self.open = np.array([c.open for c in candles], float)
        self.high = np.array([c.high for c in candles], float)
        self.low = np.array([c.low for c in candles], float)
        self.close = np.array([c.close for c in candles], float)
        self.volume = np.array([c.volume for c in candles], float)
        self.ts = [c.ts for c in candles]
        self._cache: dict = {}

    def line(self, name: str, params: dict | None, line: str) -> np.ndarray:
        name = name.upper()
        if name not in INDICATORS:
            raise ValueError(tr('未知指标 {v0}', v0=name))
        p = {**INDICATORS[name]["params"], **(params or {})}
        if name == "PRICE":
            return getattr(self, line if line in ("open", "high", "low", "close") else "close")
        key = (name, tuple(sorted(p.items())))
        if key not in self._cache:
            self._cache[key] = self._calc(name, p)
        out = self._cache[key]
        lines = INDICATORS[name]["lines"]
        return out[line if line in out else lines[0]]

    def _calc(self, name: str, p: dict) -> dict:
        c = self.close
        if name == "MA":
            return {"MA": ind.ma(c, int(p["n"]))}
        if name == "EMA":
            return {"EMA": ind.ema(c, int(p["n"]))}
        if name == "MACD":
            d, e, h = ind.macd(c, int(p["fast"]), int(p["slow"]), int(p["signal"]))
            return {"DIF": d, "DEA": e, "HIST": h}
        if name == "RSI":
            return {"RSI": ind.rsi(c, int(p["n"]))}
        if name == "KDJ":
            k, d, j = ind.kdj(self.high, self.low, c, int(p["n"]))
            return {"K": k, "D": d, "J": j}
        if name == "BOLL":
            u, m, l = ind.boll(c, int(p["n"]), float(p["k"]))
            return {"UP": u, "MID": m, "LOW": l}
        if name == "VEGAS":
            return {k: v for k, v in ind.vegas(c).items() if k in ("FILTER", "T1A", "T1B")}
        if name == "DONCHIAN":
            u, m, l = ind.donchian(self.high, self.low, int(p["n"]))
            return {"UP": u, "MID": m, "LOW": l}
        raise ValueError(name)


# ------------------------------------------------------------------ 条件模型
@dataclass
class Operand:
    ind: str = "PRICE"            # 指标名；常数时为 "CONST"
    params: dict = field(default_factory=dict)
    line: str = "close"
    value: float = 0.0            # ind == "CONST" 时的数值
    shift: int = 0                # 取 N 根之前的值（如突破用前一根的通道上轨）

    def label(self) -> str:
        s = self._label()
        return tr('{v0}[前{v1}根]', v0=s, v1=self.shift) if self.shift else s

    def _label(self) -> str:
        if self.ind == "CONST":
            return f"{self.value:g}"
        if self.ind == "PRICE":
            return {"close": tr("收盘价"), "open": tr("开盘价"), "high": tr("最高价"), "low": tr("最低价")}.get(self.line, self.line)
        p = {**INDICATORS[self.ind]["params"], **self.params}
        ps = ",".join(f"{v:g}" if isinstance(v, (int, float)) else str(v) for v in p.values())
        lines = INDICATORS[self.ind]["lines"]
        ln = "" if len(lines) == 1 else f".{self.line or lines[0]}"
        return f"{self.ind}({ps}){ln}"

    def values(self, s: Series) -> np.ndarray:
        if self.ind == "CONST":
            return np.full(s.n, float(self.value))
        a = s.line(self.ind, self.params, self.line)
        if self.shift > 0:
            a = np.r_[np.full(min(self.shift, len(a)), np.nan), a[: max(0, len(a) - self.shift)]]
        return a


def const(v: float) -> Operand:
    return Operand("CONST", value=float(v))


def price(line: str = "close") -> Operand:
    return Operand("PRICE", line=line)


def op_of(name: str, line: str = "", shift: int = 0, **params) -> Operand:
    return Operand(name.upper(), params, line or INDICATORS[name.upper()]["lines"][0], shift=shift)


@dataclass
class Cond:
    left: Operand
    op: str
    right: Operand

    def validate(self) -> "Cond":
        if self.op not in OPS:
            raise ValueError(tr('未知运算符 {v0}', v0=self.op))
        for o in (self.left, self.right):
            if o.ind != "CONST" and o.ind not in INDICATORS:
                raise ValueError(tr('未知指标 {v0}', v0=o.ind))
        return self

    def label(self) -> str:
        return f"{self.left.label()} {OPS[self.op]} {self.right.label()}"

    def eval(self, s: Series) -> np.ndarray:
        """返回长度 n 的布尔数组：第 i 根 K 线收盘时条件是否成立。"""
        a, b = self.left.values(s), self.right.values(s)
        with np.errstate(invalid="ignore"):
            if self.op == "gt":
                r = a > b
            elif self.op == "lt":
                r = a < b
            else:
                pa, pb = np.r_[np.nan, a[:-1]], np.r_[np.nan, b[:-1]]
                r = (a > b) & (pa <= pb) if self.op == "cross_up" else (a < b) & (pa >= pb)
        return np.where(np.isnan(a) | np.isnan(b), False, r)


@dataclass
class Group:
    logic: str = "and"
    conds: list[Cond] = field(default_factory=list)

    def validate(self) -> "Group":
        if self.logic not in LOGICS:
            raise ValueError(tr("组合方式必须是 and / or"))
        for c in self.conds:
            c.validate()
        return self

    def label(self) -> str:
        if not self.conds:
            return tr("（无）")
        return (tr(" 且 ") if self.logic == "and" else tr(" 或 ")).join(c.label() for c in self.conds)

    def eval(self, s: Series) -> np.ndarray:
        if not self.conds:
            return np.zeros(s.n, bool)
        rs = [c.eval(s) for c in self.conds]
        return np.logical_and.reduce(rs) if self.logic == "and" else np.logical_or.reduce(rs)


# ------------------------------------------------------------------ 脚本沙箱
def _safe_builtins() -> dict:
    import builtins
    names = ("abs", "min", "max", "sum", "len", "range", "round", "float", "int", "bool", "enumerate", "zip",
             "all", "any", "sorted", "list", "tuple", "dict", "isinstance", "str")
    return {n: getattr(builtins, n) for n in names}


class ScriptError(ValueError):
    pass


def check_script(code: str) -> ast.Module:
    """静态检查：禁止 import / while / 全局声明 / 下划线名字与属性 / 危险函数名；必须定义 on_bar(ctx)。"""
    if len(code) > 20000:
        raise ScriptError(tr("脚本过长（上限 20000 字符）"))
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        raise ScriptError(tr('脚本语法错误：第 {v0} 行 {v1}', v0=e.lineno, v1=e.msg)) from e
    has_fn = False
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            raise ScriptError(tr("脚本中不允许 import"))
        if isinstance(node, (ast.While, ast.Global, ast.Nonlocal, ast.AsyncFunctionDef, ast.Await, ast.Try)):
            raise ScriptError(tr('脚本中不允许 {v0}（循环请用 for ... in range）', v0=type(node).__name__))
        if isinstance(node, ast.Attribute) and node.attr.startswith("_"):
            raise ScriptError(tr("脚本中不允许访问下划线开头的属性"))
        if isinstance(node, ast.Name) and (node.id.startswith("_") or node.id in
                                           ("eval", "exec", "open", "compile", "getattr", "setattr", "delattr",
                                            "globals", "locals", "vars", "input", "breakpoint", "type", "object")):
            raise ScriptError(tr('脚本中不允许使用 {v0}', v0=node.id))
        if isinstance(node, ast.FunctionDef) and node.name == "on_bar":
            has_fn = True
    if not has_fn:
        raise ScriptError(tr("脚本必须定义 on_bar(ctx)，返回 'buy' / 'sell' / None"))
    return tree


class Ctx:
    """脚本可见的上下文：只含截至当前根的数据。"""

    def __init__(self, s: Series):
        self._s = s
        self.i = 0
        self.position = 0.0

    # 行情（到当前根为止）
    @property
    def open(self): return self._s.open[: self.i + 1]
    @property
    def high(self): return self._s.high[: self.i + 1]
    @property
    def low(self): return self._s.low[: self.i + 1]
    @property
    def close(self): return self._s.close[: self.i + 1]
    @property
    def volume(self): return self._s.volume[: self.i + 1]

    def _l(self, name, line="", **p):
        return self._s.line(name, p, line)[: self.i + 1]

    def ma(self, n): return self._l("MA", "MA", n=n)
    def ema(self, n): return self._l("EMA", "EMA", n=n)
    def rsi(self, n=14): return self._l("RSI", "RSI", n=n)

    def macd(self, fast=12, slow=26, signal=9):
        return tuple(self._l("MACD", k, fast=fast, slow=slow, signal=signal) for k in ("DIF", "DEA", "HIST"))

    def kdj(self, n=9): return tuple(self._l("KDJ", k, n=n) for k in ("K", "D", "J"))
    def boll(self, n=20, k=2.0): return tuple(self._l("BOLL", x, n=n, k=k) for x in ("UP", "MID", "LOW"))
    def donchian(self, n=20): return tuple(self._l("DONCHIAN", x, n=n) for x in ("UP", "MID", "LOW"))
    def vegas(self): return {k: self._l("VEGAS", k) for k in ("FILTER", "T1A", "T1B")}

    @staticmethod
    def _at(x, k: int) -> float:
        """取序列倒数第 k 个值；标量原样返回；不足则 NaN。"""
        if np.ndim(x) == 0:
            return float(x)
        return float(x[-k]) if len(x) >= k else float("nan")

    def cross_up(self, a, b) -> bool:
        return bool(self._at(a, 1) > self._at(b, 1) and self._at(a, 2) <= self._at(b, 2))

    def cross_down(self, a, b) -> bool:
        return bool(self._at(a, 1) < self._at(b, 1) and self._at(a, 2) >= self._at(b, 2))


class ScriptRunner:
    def __init__(self, code: str):
        tree = check_script(code)
        ns: dict = {"__builtins__": _safe_builtins()}
        exec(compile(tree, "<strategy>", "exec"), ns)       # noqa: S102 受限命名空间 + AST 检查
        self.fn = ns["on_bar"]

    def signal(self, ctx: Ctx):
        try:
            r = self.fn(ctx)
        except Exception as e:                                 # 脚本异常不拖垮引擎
            raise ScriptError(tr('脚本运行出错（第 {v0} 根）：{v1}: {v2}', v0=ctx.i, v1=type(e).__name__, v2=e)) from e
        return r if r in ("buy", "sell") else None


# ------------------------------------------------------------------ 策略定义与库
@dataclass
class IndicatorStrategy:
    name: str
    symbol: str = "BTC-USDT"
    side: str = "long"                        # long / short
    entry: Group = field(default_factory=Group)
    exit: Group = field(default_factory=Group)
    tp: float = 0.0                           # 止盈 %（0 = 不用）
    sl: float = 0.0                           # 止损 %
    script: str = ""                          # 非空则使用脚本，忽略条件
    desc: str = ""
    builtin: bool = False

    def validate(self) -> "IndicatorStrategy":
        if not self.name.strip():
            raise ValueError(tr("请输入策略名称"))
        if self.side not in ("long", "short"):
            raise ValueError(tr("方向必须是 long / short"))
        if self.tp < 0 or self.sl < 0:
            raise ValueError(tr("止盈止损不能为负"))
        if self.script.strip():
            check_script(self.script)
        else:
            self.entry.validate(); self.exit.validate()
            if not self.entry.conds:
                raise ValueError(tr("请至少添加一个开仓条件"))
            if not self.exit.conds and not (self.tp or self.sl):
                raise ValueError(tr("请添加平仓条件或设置止盈/止损"))
        return self

    @property
    def mode(self) -> str:
        return tr("脚本") if self.script.strip() else tr("条件")

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "IndicatorStrategy":
        def op(x): return Operand(**x)
        def grp(g): return Group(g.get("logic", "and"), [Cond(op(c["left"]), c["op"], op(c["right"])) for c in g.get("conds", [])])
        return cls(d["name"], d.get("symbol", "BTC-USDT"), d.get("side", "long"), grp(d.get("entry", {})),
                   grp(d.get("exit", {})), float(d.get("tp", 0)), float(d.get("sl", 0)), d.get("script", ""),
                   d.get("desc", ""), bool(d.get("builtin", False)))


def _cross(fast: Operand, slow: Operand, up=True) -> Cond:
    return Cond(fast, "cross_up" if up else "cross_down", slow)


def presets() -> list[IndicatorStrategy]:
    return [
        IndicatorStrategy(tr("MA 金叉死叉"), entry=Group("and", [_cross(op_of("MA", n=10), op_of("MA", n=30))]),
                          exit=Group("and", [_cross(op_of("MA", n=10), op_of("MA", n=30), False)]),
                          desc=tr("10 日均线上穿 30 日均线开多，下穿平仓"), builtin=True),
        IndicatorStrategy(tr("RSI 超卖反弹"), entry=Group("and", [Cond(op_of("RSI", n=14), "cross_up", const(30))]),
                          exit=Group("or", [Cond(op_of("RSI", n=14), "cross_down", const(70))]), sl=5,
                          desc=tr("RSI 从超卖区回升开多，进入超买区回落平仓，止损 5%"), builtin=True),
        IndicatorStrategy(tr("MACD 金叉"), entry=Group("and", [_cross(op_of("MACD", "DIF"), op_of("MACD", "DEA"))]),
                          exit=Group("and", [_cross(op_of("MACD", "DIF"), op_of("MACD", "DEA"), False)]),
                          desc=tr("DIF 上穿 DEA 开多，下穿平仓"), builtin=True),
        IndicatorStrategy(tr("布林下轨回归"), entry=Group("and", [Cond(price("close"), "cross_up", op_of("BOLL", "LOW"))]),
                          exit=Group("or", [Cond(price("close"), "cross_up", op_of("BOLL", "MID"))]), sl=4,
                          desc=tr("收盘价从下轨下方回到下轨之上开多，上穿中轨平仓"), builtin=True),
        IndicatorStrategy(tr("唐奇安突破"), entry=Group("and", [Cond(price("close"), "gt", op_of("DONCHIAN", "UP", shift=1, n=30))]),
                          exit=Group("or", [Cond(price("close"), "lt", op_of("DONCHIAN", "LOW", shift=1, n=15))]),
                          desc=tr("收盘价突破 30 周期高点开多，跌破 15 周期低点平仓（趋势突破）"), builtin=True),
        IndicatorStrategy(tr("维加斯通道趋势"), entry=Group("and", [_cross(op_of("VEGAS", "FILTER"), op_of("VEGAS", "T1A"))]),
                          exit=Group("and", [_cross(op_of("VEGAS", "FILTER"), op_of("VEGAS", "T1A"), False)]),
                          desc=tr("EMA12 上穿 EMA144 隧道开多，下穿平仓"), builtin=True),
    ]


SCRIPT_TEMPLATE = '''def on_bar(ctx):
    # ctx.close / ctx.high / ctx.low / ctx.open / ctx.volume：截至当前 K 线的数组
    # ctx.ma(n) ctx.ema(n) ctx.rsi(n) ctx.macd() ctx.kdj() ctx.boll() ctx.donchian() ctx.vegas()
    # ctx.cross_up(a, b) / ctx.cross_down(a, b)；ctx.position 为当前持仓（0 = 空仓）
    fast, slow = ctx.ma(10), ctx.ma(30)
    if ctx.position == 0 and ctx.cross_up(fast, slow):
        return "buy"
    if ctx.position != 0 and ctx.cross_down(fast, slow):
        return "sell"
    return None
'''


class StrategyLibrary:
    """本地策略库：内置预设 + 用户自定义（JSON 持久化到 CRYPTOTRADING_HOME/indicator_strategies.json）。"""

    def __init__(self, path: str | Path | None = None):
        if path is None:
            from ...config import config_dir
            path = Path(config_dir()) / "indicator_strategies.json"
        self.path = Path(path)
        self.user: list[IndicatorStrategy] = []
        self._load()

    def _load(self):
        try:
            data = json.loads(self.path.read_text("utf-8"))
            self.user = [IndicatorStrategy.from_dict(d) for d in data]
        except (OSError, ValueError, KeyError, TypeError):
            self.user = []

    def _save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps([s.to_dict() for s in self.user], ensure_ascii=False, indent=1), "utf-8")

    def all(self) -> list[IndicatorStrategy]:
        return presets() + self.user

    def save(self, st: IndicatorStrategy) -> IndicatorStrategy:
        st.validate()
        if any(p.name == st.name for p in presets()):
            raise ValueError(tr("名称与内置策略重复"))
        st.builtin = False
        self.user = [u for u in self.user if u.name != st.name] + [st]
        self._save()
        return st

    def delete(self, name: str) -> bool:
        n = len(self.user)
        self.user = [u for u in self.user if u.name != name]
        if len(self.user) != n:
            self._save()
        return len(self.user) != n


# ------------------------------------------------------------------ 信号与回测
def signals(st: IndicatorStrategy, s: Series) -> tuple[np.ndarray, np.ndarray]:
    """条件模式下的 (入场布尔数组, 出场布尔数组)。"""
    return st.entry.eval(s), st.exit.eval(s)


def backtest(st: IndicatorStrategy, candles, invest: float = 1000.0, fee: float = FEE) -> dict:
    """单品种全仓回测。信号在第 i 根收盘产生，第 i+1 根开盘价成交；止盈止损按 K 线极值触发（以触发价成交）。"""
    st.validate()
    if invest <= 0:
        raise ValueError(tr("投入必须大于 0"))
    s = Series(candles)
    n = s.n
    sign = 1 if st.side == "long" else -1
    runner = ScriptRunner(st.script) if st.script.strip() else None
    ctx = Ctx(s) if runner else None
    if not runner:
        ent, ext = signals(st, s)
    cash, qty, entry_px, cash_open = invest, 0.0, 0.0, invest
    eq, marks, trades, wins, fees = [], [], [], 0, 0.0
    pending = None                                    # "open" / "close"

    def do_open(i, px):
        nonlocal cash, qty, entry_px, fees, cash_open
        cash_open = cash
        q = cash * (1 - fee) / px
        fees += cash * fee
        qty, entry_px, cash = sign * q, px, 0.0
        marks.append({"i": i, "ts": s.ts[i], "type": "buy" if sign > 0 else "sell", "price": px, "kind": "open"})

    def do_close(i, px, why):
        nonlocal cash, qty, entry_px, wins, fees
        gross = abs(qty) * px if sign > 0 else abs(qty) * (2 * entry_px - px)
        fee_v = gross * fee
        fees += fee_v
        cash = gross - fee_v
        pnl = (px / entry_px - 1) * sign
        wins += pnl > 0
        trades.append({"open_i": next(m["i"] for m in reversed(marks) if m["kind"] == "open"), "close_i": i,
                       "entry": entry_px, "exit": px, "pnl_pct": pnl, "pnl": cash - cash_open, "why": why})
        marks.append({"i": i, "ts": s.ts[i], "type": "sell" if sign > 0 else "buy", "price": px, "kind": "close", "why": why})
        qty, entry_px = 0.0, 0.0

    for i in range(n):
        # 1) 成交上一根收盘产生的信号
        if pending == "open" and qty == 0:
            do_open(i, s.open[i])
        elif pending == "close" and qty != 0:
            do_close(i, s.open[i], tr("信号平仓"))
        pending = None
        # 2) 持仓内止盈止损（用极值）
        if qty != 0 and (st.tp or st.sl):
            hi_pnl = ((s.high[i] if sign > 0 else s.low[i]) / entry_px - 1) * sign
            lo_pnl = ((s.low[i] if sign > 0 else s.high[i]) / entry_px - 1) * sign
            if st.sl and lo_pnl <= -st.sl / 100:
                do_close(i, entry_px * (1 - sign * st.sl / 100), tr("止损"))
            elif st.tp and hi_pnl >= st.tp / 100:
                do_close(i, entry_px * (1 + sign * st.tp / 100), tr("止盈"))
        mark = cash if qty == 0 else (abs(qty) * s.close[i] if sign > 0 else abs(qty) * (2 * entry_px - s.close[i]))
        eq.append(float(mark))
        # 3) 本根收盘产生新信号，下一根开盘执行
        if i == n - 1:
            continue
        if runner:
            ctx.i, ctx.position = i, qty
            sig = runner.signal(ctx)
            want_open = sig == ("buy" if sign > 0 else "sell")
            want_close = sig == ("sell" if sign > 0 else "buy")
        else:
            want_open, want_close = bool(ent[i]), bool(ext[i])
        if qty == 0 and want_open:
            pending = "open"
        elif qty != 0 and want_close:
            pending = "close"
    if qty != 0:                                       # 期末按收盘价结算，便于统计胜率
        do_close(n - 1, s.close[-1], tr("期末结算"))
        eq[-1] = float(cash)
    return _stats(eq, s, invest, trades, wins, fees, marks)


def _stats(eq, s: Series, invest, trades, wins, fees, marks) -> dict:
    eq = eq or [invest]
    peak, mdd = eq[0], 0.0
    for v in eq:
        peak = max(peak, v)
        mdd = max(mdd, (peak - v) / peak if peak else 0)
    days = max(1.0, (s.ts[-1] - s.ts[0]) / 86400000) if s.n > 1 else 1.0
    total = eq[-1] / invest - 1
    from .metrics import bar_ms, detail_metrics
    detail = detail_metrics(eq, invest, days, trades, bar_ms(s.ts), fees)
    return {"return": total, "month_return": total / days * 30, "max_drawdown": mdd, "equity": eq, "days": days,
            "trades": trades, "n_trades": len(trades), "win_rate": wins / len(trades) if trades else 0.0,
            "fees": fees, "marks": marks, "note": DISCLAIMER, "detail": detail}


# ------------------------------------------------------------------ 纸面运行
@dataclass
class IndicatorBot:
    strategy: IndicatorStrategy
    invest: float
    state: str = "running"
    mode: str = tr("纸面")
    equity: list[float] = field(default_factory=list)
    logs: list[str] = field(default_factory=list)
    marks: list[dict] = field(default_factory=list)
    started: float = field(default_factory=time.time)
    cursor: int = 0

    @property
    def title(self) -> str:
        return f"{self.strategy.name} · {self.strategy.symbol}"

    @property
    def pnl(self) -> float:
        return (self.equity[-1] if self.equity else self.invest) - self.invest

    def log(self, msg: str) -> None:
        self.logs.append(time.strftime("%H:%M:%S ") + msg); del self.logs[:-200]

    def advance(self, candles, steps: int = 1) -> None:
        """用已回放的 K 线推进：每次对 candles[: cursor+1] 做一次完整回测，取权益与最新信号（演示/纸面用，数据量小）。"""
        if self.state != "running":
            return
        self.cursor = min(len(candles), max(60, self.cursor + steps))
        r = backtest(self.strategy, candles[: self.cursor], self.invest)
        self.equity = r["equity"]
        new = r["marks"][len(self.marks):]
        for m in new:
            self.log(f"{tr('买入') if m['type'] == 'buy' else tr('卖出')} @ {m['price']:,.4f}" + (f"（{m['why']}）" if m.get("why") else ""))
        self.marks = r["marks"]


class IndicatorBotManager:
    def __init__(self):
        self.bots: list[IndicatorBot] = []

    def create(self, st: IndicatorStrategy, invest: float, live: bool = False, agree_risk: bool = False) -> IndicatorBot:
        st.validate()
        if invest <= 0:
            raise ValueError(tr("投入金额必须大于 0"))
        if live:
            if not agree_risk:
                raise PermissionError(tr("实盘需先勾选风险协议"))
            raise NotImplementedError(tr("实盘网关尚未接入，仅支持模拟/纸面"))
        bot = IndicatorBot(st, invest)
        bot.log(tr('启动（纸面）：{v0}，投入 {v1:,.2f} USDT', v0=st.name, v1=invest))
        self.bots.append(bot)
        return bot

    def stop(self, bot: IndicatorBot) -> None:
        bot.state = "stopped"; bot.log(tr("手动停止"))

    def remove(self, bot: IndicatorBot) -> None:
        self.bots.remove(bot)
