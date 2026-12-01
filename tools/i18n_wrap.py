# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""把指定文件中未经 tr 的中文字符串常量包成 tr(...)（跳过 f-string 片段、比较运算、下标、字典键）。用法：python tools/i18n_wrap.py 文件..."""
import ast, sys, re
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import i18n_check as ck

def run(p):
    src = Path(p).read_text(encoding="utf-8")
    tree = ast.parse(src)
    flagged = {ln for ln, _ in ck.scan_file(Path(p))}
    parents = {}
    for n in ast.walk(tree):
        for c in ast.iter_child_nodes(n):
            parents[c] = n
    skip = ck._docstrings(tree)
    for n in ast.walk(tree):
        if isinstance(n, ast.Call):
            f = n.func
            name = f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else ""
            if name in ck.SKIP_CALLS:
                for a in ast.walk(n):
                    skip.add(id(a))
    lines = src.splitlines(keepends=True)
    offs = [0]
    for l in lines: offs.append(offs[-1] + len(l.encode()))
    b = src.encode()
    edits = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in skip and ck.CJK.search(n.value):
            par = parents.get(n)
            if isinstance(par, (ast.JoinedStr, ast.FormattedValue, ast.Compare, ast.Subscript)): continue
            if isinstance(par, ast.Dict) and n in par.keys: continue
            if n.lineno != n.end_lineno: continue
            s = offs[n.lineno-1] + n.col_offset
            e = offs[n.end_lineno-1] + n.end_col_offset
            edits.append((s, e))
    for s, e in sorted(edits, reverse=True):
        b = b[:s] + b"tr(" + b[s:e] + b")" + b[e:]
    out = b.decode()
    if edits and not re.search(r"^from (\.+|cryptotrading\.)i18n import .*\btr\b", out, re.M):
        # insert import after __future__ import
        depth = "..." if "/ui/pages/" in p or "/ui/widgets/" in p else ".." if "/ui/" in p else "."
        imp = f"from {depth}i18n import tr\n"
        m = re.search(r"^from __future__ import annotations\n", out, re.M)
        out = out[:m.end()] + imp + out[m.end():] if m else imp + out
    Path(p).write_text(out, encoding="utf-8")
    print(p, len(edits))
for p in sys.argv[1:]: run(p)
