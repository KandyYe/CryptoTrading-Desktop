# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""图表页示例数据：由行情/K线生成 ECharts option（纯函数，便于单测）。"""
from __future__ import annotations
from cryptotrading.i18n import tr
import math
from ...core.datahub import demo_candles, demo_tickers

SYMBOLS = ["BTC/USDT", "ETH/USDT", "SOL/USDT", "XRP/USDT", "DOGE/USDT", "BNB/USDT",
           "ADA/USDT", "AVAX/USDT", "LINK/USDT", "TON/USDT", "DOT/USDT", "LTC/USDT"]
DEMO_ASSETS = [("BTC", 48.0), ("ETH", 24.0), ("SOL", 9.0), ("USDT", 12.0), (tr("其他"), 7.0)]


def base(sym: str) -> str:
    return sym.split("/")[0]


def get_demo_tickers(n: int = 24):
    syms = SYMBOLS + [f"COIN{i}/USDT" for i in range(max(0, n - len(SYMBOLS)))]
    return demo_tickers(syms)


def asset_pie(assets=None) -> dict:
    assets = assets or DEMO_ASSETS
    return {"title": {"text": tr("账户资产分布")}, "legend": {},
            "series": [{"type": "pie", "radius": ["40%", "70%"],
                        "data": [{"name": n, "value": v} for n, v in assets]}]}


def asset_pie_items(items, top: int = 4, min_share: float = 0.001) -> list[tuple[str, float]]:
    """持仓 [(币种, 价值)] → 饼图项：最多前 top 个且占比 ≥ min_share，其余并入「其他」（占比过小则不显示）。"""
    items = sorted([(n, float(v)) for n, v in items if v and v > 0], key=lambda x: x[1], reverse=True)
    tot = sum(v for _, v in items)
    if tot <= 0:
        return []
    n = top + 1 if len(items) == top + 1 else top   # 恰好多一个时直接显示，不并成「其他」
    head = [x for x in items[:n] if x[1] / tot >= min_share]
    rest = tot - sum(v for _, v in head)
    return head + ([(tr("其他"), rest)] if rest / tot >= min_share else [])


def asset_pie_option(items) -> dict:
    """资产页持仓币种饼图：与图表页「账户资产分布」同款样式（标题由卡片头承担）。"""
    return {"legend": {},
            "series": [{"type": "pie", "name": tr("账户资产分布"), "radius": ["40%", "70%"],
                        "data": [{"name": n, "value": round(v, 2)} for n, v in items]}]}


def change_hist(tickers) -> dict:
    d = [t.change_pct for t in tickers if t.open24h]
    return {"title": {"text": tr("全市场 24h 涨跌幅分布(%)")}, "series": [{"name": tr("币种数"), "data": d}]}


def top_volume(tickers, n: int = 20) -> dict:
    top = sorted(tickers, key=lambda t: t.quote_vol24h, reverse=True)[:n]
    return {"title": {"text": tr('24h 成交额前 {v0}（百万 USDT）', v0=len(top))},
            "xAxis": {"type": "category", "data": [base(t.symbol) for t in top]},
            "series": [{"name": tr("成交额"), "data": [round(t.quote_vol24h / 1e6, 2) for t in top]}]}


def returns(closes: list[float]) -> list[float]:
    return [closes[i] / closes[i - 1] - 1 for i in range(1, len(closes)) if closes[i - 1]]


def corr(a: list[float], b: list[float]) -> float:
    n = min(len(a), len(b))
    if n < 2:
        return 0.0
    a, b = a[-n:], b[-n:]
    ma, mb = sum(a) / n, sum(b) / n
    va = sum((x - ma) ** 2 for x in a); vb = sum((y - mb) ** 2 for y in b)
    if va <= 0 or vb <= 0:
        return 0.0
    return sum((x - ma) * (y - mb) for x, y in zip(a, b)) / math.sqrt(va * vb)


def corr_heatmap(closes: dict[str, list[float]]) -> dict:
    names = list(closes)
    rets = {k: returns(v) for k, v in closes.items()}
    data = [[i, j, round(1.0 if i == j else corr(rets[names[i]], rets[names[j]]), 2)]
            for i in range(len(names)) for j in range(len(names))]
    return {"title": {"text": tr("主流币价格相关性（收益率）")},
            "xAxis": {"data": names}, "yAxis": {"data": names},
            "visualMap": {"min": -1, "max": 1}, "series": [{"data": data, "label": {"show": True}}]}


def normalized_lines(closes: dict[str, list[float]]) -> dict:
    n = min(len(v) for v in closes.values()) if closes else 0
    series = [{"name": k, "smooth": True,
               "data": [round(x / v[-n] * 100, 2) for x in v[-n:]]} for k, v in closes.items() if n and v[-n]]
    return {"title": {"text": tr("多币种归一化走势（起点=100）")}, "legend": {},
            "xAxis": {"type": "category", "data": list(range(n))}, "series": series}


def ls_gauge(ratio: float = 1.2) -> dict:
    return {"title": {"text": tr("多空比")}, "series": [{"type": "gauge", "min": 0, "max": 3, "splitNumber": 6,
            "axisLine": {"colors": [[0.33, "#ee6666"], [0.66, "#fac858"], [1, "#91cc75"]]},
            "data": [{"name": tr("多空比"), "value": round(ratio, 2)}]}]}


def demo_closes(symbols=None, n: int = 120) -> dict[str, list[float]]:
    return {base(s): [c.close for c in demo_candles(s, "1d", n)] for s in (symbols or SYMBOLS[:8])}


def style_samples() -> dict[str, dict]:
    """组件全样式展示：key -> (类名, option)。"""
    cats = [tr("周一"), tr("周二"), tr("周三"), tr("周四"), tr("周五")]
    ser = [{"name": "A", "data": [5, 8, 6, 9, 7]}, {"name": "B", "data": [3, 4, 7, 5, 8]}]
    x = {"xAxis": {"type": "category", "data": cats}, "legend": {}}
    return {
        "平滑面积折线": ("LineChart", {**x, "series": [{**s, "smooth": True, "areaStyle": {}} for s in ser]}),  # i18n-ok 逻辑键/演示/日志
        "堆叠柱状": ("BarChart", {**x, "series": [{**s, "stack": "t"} for s in ser]}),  # i18n-ok 逻辑键/演示/日志
        "南丁格尔玫瑰": ("PieChart", {"legend": {}, "series": [{"type": "pie", "roseType": "radius",  # i18n-ok 逻辑键/演示/日志
                         "data": [{"name": c, "value": v} for c, v in zip(cats, [10, 22, 18, 30, 12])]}]}),  # i18n-ok 逻辑键/演示/日志
        "气泡散点": ("ScatterChart", {"series": [{"name": "s", "data": [[1, 2, 8], [2, 5, 20], [3, 3, 12], [4, 7, 30]]}]}),  # i18n-ok 逻辑键/演示/日志
        "雷达": ("RadarChart", {"legend": {}, "radar": {"indicator": [{"name": n, "max": 100} for n in "ABCDE"]},  # i18n-ok 逻辑键/演示/日志
                 "series": [{"data": [{"name": "x", "value": [80, 60, 90, 40, 70]}]}]}),  # i18n-ok 逻辑键/演示/日志
        "箱线": ("BoxplotChart", {"xAxis": {"data": ["a", "b", "c"]},  # i18n-ok 逻辑键/演示/日志
                 "series": [{"data": [[1, 2, 3, 4, 5], [2, 3, 5, 7, 9], [1, 4, 5, 6, 12]]}]}),  # i18n-ok 逻辑键/演示/日志
        "漏斗": ("FunnelChart", {"series": [{"data": [{"name": tr("访问"), "value": 100}, {"name": tr("注册"), "value": 60},  # i18n-ok 逻辑键/演示/日志
                 {"name": tr("下单"), "value": 30}, {"name": tr("复购"), "value": 12}]}]}),  # i18n-ok 逻辑键/演示/日志
        "进度环": ("GaugeChart", None),  # i18n-ok 逻辑键/演示/日志
    }
