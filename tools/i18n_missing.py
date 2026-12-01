# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""列出指定文件里 tr("中文") 中英文词典尚缺的键。用法：python tools/i18n_missing.py 文件..."""
import ast, re, sys, json
sys.path.insert(0, ".")
from cryptotrading.i18n.en_US import EN
keys = []
for f in sys.argv[1:]:
    t = ast.parse(open(f, encoding="utf-8").read())
    for n in ast.walk(t):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "tr" and n.args and isinstance(n.args[0], ast.Constant):
            v = n.args[0].value
            if re.search(r"[\u4e00-\u9fff]", v) and v not in EN and v not in keys:
                keys.append(v)
print(len(keys)); print(json.dumps(keys, ensure_ascii=False))
