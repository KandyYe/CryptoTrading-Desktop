# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""把含中文的 f-string 自动改写为 tr("模板{v0:.2f}", v0=表达式)。用法：python tools/i18n_fstr.py 文件... ；打印新增模板键。"""
import ast, re, sys
CJK = re.compile(r"[\u4e00-\u9fff]")
SKIP = {"tr", "debug", "info", "warning", "error", "exception", "critical", "print", "mark", "write"}

def conv(node):
    parts, kws = [], []
    def fv(v):
        i = len(kws)
        kws.append(ast.unparse(v.value))
        s = "{v%d" % i
        if v.conversion != -1:
            s += "!" + chr(v.conversion)
        if v.format_spec is not None:
            s += ":" + "".join(c.value.replace("{", "{{").replace("}", "}}") if isinstance(c, ast.Constant) else fv(c) for c in v.format_spec.values)
        return s + "}"
    for p in node.values:
        if isinstance(p, ast.Constant):
            parts.append(p.value.replace("{", "{{").replace("}", "}}"))
        else:
            parts.append(fv(p))
    return "".join(parts), kws

def process(path):
    src = open(path, encoding="utf-8").read()
    tree = ast.parse(src)
    skip = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Call):
            f = n.func
            name = f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else ""
            if name in SKIP:
                for a in ast.walk(n):
                    skip.add(id(a))
    cands = [n for n in ast.walk(tree) if isinstance(n, ast.JoinedStr) and id(n) not in skip
             and any(isinstance(p, ast.Constant) and CJK.search(p.value) for p in n.values)]
    # 仅处理最外层
    inner = set()
    for n in cands:
        for a in ast.walk(n):
            if a is not n: inner.add(id(a))
    cands = [n for n in cands if id(n) not in inner]
    lines = src.encode().split(b"\n")
    offs = [0]
    for l in lines: offs.append(offs[-1] + len(l) + 1)
    b = src.encode()
    keys = []
    for n in sorted(cands, key=lambda n: -(offs[n.lineno - 1] + n.col_offset)):
        s = offs[n.lineno - 1] + n.col_offset
        e = offs[n.end_lineno - 1] + n.end_col_offset
        tpl, kws = conv(n)
        keys.append(tpl)
        call = "tr(%r%s)" % (tpl, "".join(", v%d=%s" % (i, k) for i, k in enumerate(kws)))
        b = b[:s] + call.encode() + b[e:]
    open(path, "w", encoding="utf-8").write(b.decode())
    return keys[::-1]

if __name__ == "__main__":
    for p in sys.argv[1:]:
        for k in process(p): print(k)
