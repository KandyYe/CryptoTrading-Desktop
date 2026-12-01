# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
import ast
from pathlib import Path
from cryptotrading.i18n.en_US import EN
from cryptotrading.i18n import set_language, tr

ROOT = Path(__file__).resolve().parents[1] / "cryptotrading"


def test_ui_tr_template_keys_have_english():
    miss = []
    for f in (ROOT / "ui").rglob("*.py"):
        for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "tr" and n.args \
                    and isinstance(n.args[0], ast.Constant) and isinstance(n.args[0].value, str):
                s = n.args[0].value
                if any("\u4e00" <= c <= "\u9fff" for c in s) and s not in EN:
                    miss.append(s)
    assert not miss, miss


def test_placeholder_formatting_both_languages():
    try:
        set_language("en_US")
        assert tr("共 {v0} 个", v0=3) == "3 total"
        assert tr("{v0:.1f} 天", v0=2.5) == "2.5 days"
        set_language("zh_CN")
        assert tr("共 {v0} 个", v0=3) == "共 3 个"
    finally:
        set_language("zh_CN")


def test_placeholders_match_between_key_and_english():
    import re
    pat = re.compile(r"\{(v\d+)")
    for k, v in EN.items():
        if "{v" in k:
            assert set(pat.findall(k)) >= set(pat.findall(v)), k
