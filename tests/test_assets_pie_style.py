# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
from cryptotrading.ui.charts.gallery_data import asset_pie_items, asset_pie_option


def test_items_merge_and_filter():
    it = asset_pie_items([("BTC", 98.1), ("USDT", 1.9), ("ETH", 1e-9), ("LTC", 0)])
    assert [n for n, _ in it] == ["BTC", "USDT"]          # 极小/零值不进图例
    it = asset_pie_items([(c, v) for c, v in zip("ABCDEF", [50, 20, 10, 8, 7, 5])])
    assert [n for n, _ in it] == ["A", "B", "C", "D", "其他"] and abs(it[-1][1] - 12) < 1e-9
    it = asset_pie_items([(c, v) for c, v in zip("ABCDE", [50, 20, 10, 8, 7])])
    assert [n for n, _ in it] == list("ABCDE")            # 恰好 5 个全显示
    assert asset_pie_items([]) == []


def test_option_matches_gallery_style():
    o = asset_pie_option([("BTC", 1.0)])
    assert "legend" in o and o["series"][0]["radius"] == ["40%", "70%"]
