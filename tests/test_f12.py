# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
from cryptotrading.core.derivatives import demo_derivatives, parse_binance, parse_bybit, parse_okx


def test_okx():
    d = parse_okx({"data": [{"fundingRate": "0.0001"}]},
                  {"data": [{"fundingTime": "2", "fundingRate": "0.0002"}, {"fundingTime": "1", "fundingRate": "0.0001"}]},
                  {"data": [["2", "100", "x"], ["1", "90", "x"]]}, {"data": [["1", "1.5"]]})
    assert d.funding_rate == 0.0001 and d.funding_hist[0][0] == 1 and d.oi_hist[-1][1] == 100 and d.ls_hist == [(1, 1.5)]


def test_binance():
    d = parse_binance({"lastFundingRate": "0.0003"}, [{"fundingTime": 1, "fundingRate": "0.1"}],
                      [{"timestamp": 1, "sumOpenInterest": "5"}], [{"timestamp": 1, "longShortRatio": "1.2"}])
    assert d.funding_rate == 0.0003 and d.oi_hist == [(1, 5.0)] and d.ls_hist == [(1, 1.2)]


def test_bybit():
    d = parse_bybit({"result": {"list": [{"fundingRate": "0.0002"}]}},
                    {"result": {"list": [{"fundingRateTimestamp": "1", "fundingRate": "0.1"}]}},
                    {"result": {"list": [{"timestamp": "1", "openInterest": "7"}]}},
                    {"result": {"list": [{"timestamp": "1", "buyRatio": "0.6", "sellRatio": "0.4"}]}})
    assert d.funding_rate == 0.0002 and abs(d.ls_hist[0][1] - 1.5) < 1e-9


def test_page(qapp, monkeypatch):
    monkeypatch.setenv("CRYPTOTRADING_DEMO", "1")
    from cryptotrading.ui.pages.derivatives_page import DerivativesPage
    p = DerivativesPage()
    p.load()
    assert p.data and len(p.data.oi_hist) == 48
