# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
import os
os.environ["CRYPTOTRADING_DEMO"] = "1"
import json
import numpy as np
import pytest
from cryptotrading.core.models import Candle
from cryptotrading.core.datahub import demo_candles
from cryptotrading.core.strategy.indicator_strategy import (
    Cond, Group, IndicatorStrategy, IndicatorBotManager, Operand, ScriptError, ScriptRunner, Series, StrategyLibrary,
    SCRIPT_TEMPLATE, backtest, check_script, const, op_of, presets, price)


def C(i, o, h=None, l=None, c=None):
    c = o if c is None else c
    return Candle(i * 3600000, o, h or max(o, c), l or min(o, c), c, 1.0)


def test_cross_and_threshold_conditions():
    cs = [C(i, p) for i, p in enumerate([10, 9, 8, 9, 11, 12, 10, 8])]
    s = Series(cs)
    up = Cond(price("close"), "cross_up", const(10)).eval(s)
    dn = Cond(price("close"), "cross_down", const(10)).eval(s)
    assert list(np.where(up)[0]) == [4] and list(np.where(dn)[0]) == [1, 7]
    gt = Cond(price("close"), "gt", const(10)).eval(s)
    assert list(np.where(gt)[0]) == [4, 5]


def test_group_and_or():
    s = Series([C(i, p) for i, p in enumerate([1, 2, 3, 4, 5])])
    a, b = Cond(price(), "gt", const(2)), Cond(price(), "lt", const(5))
    assert list(np.where(Group("and", [a, b]).eval(s))[0]) == [2, 3]
    assert list(np.where(Group("or", [a, b]).eval(s))[0]) == [0, 1, 2, 3, 4]
    assert not Group("and", []).eval(s).any()


def test_nan_indicator_never_signals():
    s = Series([C(i, 10 + i) for i in range(10)])
    assert not Cond(op_of("MA", n=50), "gt", const(0)).eval(s).any()


def test_executes_next_bar_open_no_lookahead():
    # 第 2 根收盘价上穿 10 → 第 3 根开盘成交
    cs = [C(0, 9), C(1, 9), C(2, 11), C(3, 12, c=13), C(4, 13, c=9), C(5, 9)]
    st = IndicatorStrategy("t", entry=Group("and", [Cond(price(), "cross_up", const(10))]),
                           exit=Group("and", [Cond(price(), "cross_down", const(10))]))
    r = backtest(st, cs, 1000.0, fee=0.0)
    opens = [m for m in r["marks"] if m["kind"] == "open"]
    assert opens[0]["i"] == 3 and opens[0]["price"] == 12
    t = r["trades"][0]
    assert t["entry"] == 12 and t["exit"] == 9 and r["n_trades"] == 1 and r["win_rate"] == 0
    assert r["equity"][-1] == pytest.approx(1000 * 9 / 12)


def test_take_profit_and_stop_loss_and_short():
    cs = [C(0, 100), C(1, 100), C(2, 100, h=106, l=99, c=105), C(3, 105), C(4, 105)]
    st = IndicatorStrategy("tp", entry=Group("and", [Cond(price(), "gt", const(0))]), tp=5)
    r = backtest(st, cs, 1000.0, fee=0.0)
    assert r["trades"][0]["why"] == "止盈" and r["trades"][0]["exit"] == pytest.approx(105)
    st2 = IndicatorStrategy("sl", entry=Group("and", [Cond(price(), "gt", const(0))]), sl=2)
    cs2 = [C(0, 100), C(1, 100), C(2, 100, h=100, l=90, c=92), C(3, 92), C(4, 92)]
    r2 = backtest(st2, cs2, 1000.0, fee=0.0)
    assert r2["trades"][0]["why"] == "止损" and r2["trades"][0]["pnl_pct"] == pytest.approx(-0.02)
    sh = IndicatorStrategy("sh", side="short", entry=Group("and", [Cond(price(), "gt", const(0))]), sl=50)
    r3 = backtest(sh, [C(0, 100), C(1, 100), C(2, 90), C(3, 80)], 1000.0, fee=0.0)
    assert r3["return"] == pytest.approx(0.2) and r3["marks"][0]["type"] == "sell"


def test_validate():
    with pytest.raises(ValueError):
        IndicatorStrategy("x").validate()
    with pytest.raises(ValueError):
        IndicatorStrategy("", entry=Group("and", [Cond(price(), "gt", const(1))]), tp=1).validate()
    with pytest.raises(ValueError):
        IndicatorStrategy("x", entry=Group("and", [Cond(price(), "gt", const(1))])).validate()  # 没有平仓条件
    with pytest.raises(ValueError):
        IndicatorStrategy("x", entry=Group("and", [Cond(Operand("FOO"), "gt", const(1))]), tp=1).validate()
    with pytest.raises(ValueError):
        Cond(price(), "bad", const(1)).validate()


def test_presets_backtest_deterministic():
    cs = demo_candles("BTC-USDT", "1h", 400)
    names = set()
    for st in presets():
        a, b = backtest(st, cs), backtest(st, cs)
        assert a["return"] == b["return"] and len(a["equity"]) == 400 and a["max_drawdown"] >= 0
        names.add(st.name)
    assert len(names) == 6


def test_script_sandbox_blocks():
    for bad in ("import os\ndef on_bar(ctx): return None",
                "def on_bar(ctx):\n    while True: pass",
                "def on_bar(ctx):\n    return ctx.__class__",
                "def on_bar(ctx):\n    return open('/etc/passwd')",
                "def on_bar(ctx):\n    return eval('1')",
                "x = 1",
                "def on_bar(ctx:"):
        with pytest.raises(ScriptError):
            check_script(bad)
    with pytest.raises(ScriptError):
        check_script("a" * 20001)


def test_script_runtime_error_and_builtins_limited():
    r = ScriptRunner("def on_bar(ctx):\n    return len(ctx.close) // 0")
    from cryptotrading.core.strategy.indicator_strategy import Ctx
    ctx = Ctx(Series([C(i, 10) for i in range(5)]))
    with pytest.raises(ScriptError):
        r.signal(ctx)
    # __import__ 以下划线开头在静态检查已拒绝
    with pytest.raises(ScriptError):
        check_script("def on_bar(ctx):\n    return __import__('os')")


def test_script_matches_condition_strategy_and_no_lookahead():
    cs = demo_candles("ETH-USDT", "1h", 400)
    cond = backtest(presets()[0], cs)
    script = backtest(IndicatorStrategy("s", script=SCRIPT_TEMPLATE), cs)
    assert cond["return"] == pytest.approx(script["return"]) and cond["n_trades"] == script["n_trades"]
    # ctx 只暴露到当前根
    seen = []
    code = "def on_bar(ctx):\n    return None if len(ctx.close) == len(ctx.ma(3)) else 'buy'"
    st = IndicatorStrategy("lk", script=code)
    assert backtest(st, cs)["n_trades"] == 0
    assert seen == []


def test_library_persist_and_roundtrip(tmp_path):
    p = tmp_path / "lib.json"
    lib = StrategyLibrary(p)
    st = IndicatorStrategy("我的 RSI", symbol="ETH-USDT", entry=Group("or", [Cond(op_of("RSI", n=7), "cross_up", const(25))]),
                           exit=Group("and", [Cond(op_of("DONCHIAN", "UP", shift=1, n=10), "lt", price())]), tp=3, sl=2)
    lib.save(st)
    lib2 = StrategyLibrary(p)
    assert [s.name for s in lib2.user] == ["我的 RSI"]
    back = lib2.user[0]
    assert back.to_dict() == st.to_dict() and back.exit.conds[0].left.shift == 1
    assert len(lib2.all()) == 7
    with pytest.raises(ValueError):
        lib2.save(IndicatorStrategy(presets()[0].name, entry=st.entry, tp=1))
    assert lib2.delete("我的 RSI") and StrategyLibrary(p).user == []
    p.write_text("{坏", "utf-8")
    assert StrategyLibrary(p).user == []


def test_bot_manager_paper_only():
    m = IndicatorBotManager()
    st = presets()[2]
    bot = m.create(st, 1000)
    cs = demo_candles("BTC-USDT", "1h", 400)
    for _ in range(80):
        bot.advance(cs, 3)
    assert len(bot.equity) >= 60 and bot.logs
    with pytest.raises(PermissionError):
        m.create(st, 1000, live=True)
    with pytest.raises(NotImplementedError):
        m.create(st, 1000, live=True, agree_risk=True)
    with pytest.raises(ValueError):
        m.create(st, 0)
    m.stop(bot); n = len(bot.equity); bot.advance(cs, 5); assert len(bot.equity) == n


# ---------------- UI ----------------
def test_ui_flow(qapp, tmp_path, monkeypatch):
    from qfluentwidgets import setTheme, Theme
    setTheme(Theme.DARK)
    from cryptotrading.ui.pages.strategy_page import StrategyPage
    from cryptotrading.ui.pages.indicator_view import IndicatorView, parse_params
    assert parse_params("n=20, k=2.5, shift=1") == ({"n": 20, "k": 2.5}, 1)
    with pytest.raises(ValueError):
        parse_params("abc")
    page = StrategyPage(favorites={"BTC-USDT"})
    v = page.indicatorView
    v.lib = StrategyLibrary(tmp_path / "l.json"); v.refresh_lib()
    assert page.menu.count() >= 5 and len(v.cards) == 6
    monkeypatch.setattr(v, "confirm", lambda *a: True)
    # 详情 -> 编辑页回测
    v.open_detail(presets()[2])
    assert v.seg.currentRouteKey() == "edit" and v.last_result["n_trades"] > 0
    assert v.tradeTable.rowCount() == v.last_result["n_trades"]
    assert len(v.signalChart.marks) > 0
    # 条件编辑：改成 RSI 条件并保存
    v.new_strategy(); v.nameEdit.setText("测试策略")
    v.entryEd.set(Group("and", [Cond(op_of("RSI", n=14), "lt", const(35))]))
    v.exitEd.set(Group("and", [Cond(op_of("RSI", n=14), "gt", const(60))]))
    assert v.run_backtest() is not None
    assert v.save_strategy().name == "测试策略" and len(v.cards) == 7
    # 非法：无开仓条件
    v.entryEd.set(Group("and", []))
    assert v.run_backtest() is None and "策略无效" in v.statLabel.text()
    # 脚本模式
    v.modeSeg.setCurrentItem("script"); v._on_mode("script")
    assert v.run_backtest() is not None
    v.scriptEdit.setPlainText("import os\ndef on_bar(ctx): pass")
    assert v.run_backtest() is None
    # 运行：模拟 + 实盘被拒绝
    bot = v.run_strategy(presets()[0])
    assert bot and v.table.rowCount() == 1 and v.seg.currentRouteKey() == "run"
    assert v.run_strategy(presets()[0], live=True) is None and len(v.manager.bots) == 1
    v.tick(); v.table.selectRow(0); v.stop_selected()
    assert v.manager.bots[0].state == "stopped"
    v.delete_selected(); assert v.table.rowCount() == 0
    # 删除自定义策略
    card = next(c for c in v.cards if c.st.name == "测试策略")
    v.delete_strategy(card.st); assert len(v.cards) == 6
    setTheme(Theme.LIGHT)
