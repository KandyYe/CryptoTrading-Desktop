# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""扫描 cryptotrading/ 下 .py 中未经 tr() 的中文界面字符串（注释、docstring、日志调用除外）。
用法：python tools/i18n_check.py [路径...] [--summary]"""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

CJK = re.compile(r"[\u4e00-\u9fff]")
SKIP_CALLS = {"tr", "debug", "info", "warning", "error", "exception", "critical", "print", "mark"}
SKIP_FILES = {"en_US.py", "startup_log.py", "crash.py"}  # startup_log、crash：开发者诊断日志与崩溃兜底，不翻译


def _docstrings(tree):
    ids = set()
    for n in ast.walk(tree):
        if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            b = n.body
            if b and isinstance(b[0], ast.Expr) and isinstance(b[0].value, ast.Constant) and isinstance(b[0].value.value, str):
                ids.add(id(b[0].value))
    return ids


def scan_file(path: Path):
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except SyntaxError:
        return []
    skip = _docstrings(tree)
    for n in ast.walk(tree):
        if isinstance(n, ast.Call):
            f = n.func
            name = f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else ""
            if name in SKIP_CALLS:
                for a in ast.walk(n):
                    if isinstance(a, ast.Constant):
                        skip.add(id(a))
    out = []
    lines = path.read_text(encoding='utf-8').splitlines()
    for n in ast.walk(tree):
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in skip and CJK.search(n.value):
            if 'i18n-ok' in lines[n.lineno - 1]:
                continue
            out.append((n.lineno, n.value.strip()[:60]))
    return sorted(out)


def main(argv):
    summary = "--summary" in argv
    roots = [Path(a) for a in argv if not a.startswith("--")] or [Path(__file__).resolve().parents[1] / "cryptotrading"]
    total = 0
    for root in roots:
        files = [root] if root.is_file() else sorted(root.rglob("*.py"))
        for f in files:
            if f.name in SKIP_FILES or f.name.startswith("en_US"):
                continue
            hits = scan_file(f)
            total += len(hits)
            if hits and summary:
                print(f"{len(hits):4d}  {f}")
            elif hits:
                for ln, s in hits:
                    print(f"{f}:{ln}: {s}")
    print(f"共 {total} 处未翻译", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
