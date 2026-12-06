#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Trich xuat toan bo ham API tu smsv1.py / smsv2.py -> apis.py
- bo banner() / run()
- doi ten ham trung (v2 trung v1 -> suffix _v2)
- va bug tham so (ahamove dung bien 'phone' nhung khai bao 'sdt')
- chen timeout mac dinh cho requests
"""
import ast
import os
import textwrap

import sys
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def _find(name, fallback):
    for cand in (os.path.join(os.getcwd(), name),
                 os.path.join(ROOT, name),
                 os.path.join(HERE, name),
                 fallback):
        if cand and os.path.exists(cand):
            return cand
    raise SystemExit("khong tim thay %s - dat file smsv1.py / smsv2.py canh thu muc asn-sms-bot" % name)


SRC = [
    ("v1", sys.argv[1] if len(sys.argv) > 1 else _find("smsv1.py", "/var/deepbot/uploads/5752266245/1796547714_smsv1.py")),
    ("v2", sys.argv[2] if len(sys.argv) > 2 else _find("smsv2.py", "/var/deepbot/uploads/5752266245/1796547714_smsv2.py")),
]
SKIP = {"banner", "run", "main"}


def collect(path):
    raw = open(path, encoding="utf-8", errors="replace").read()
    lines = raw.splitlines()
    tree = ast.parse(raw)
    out = []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name not in SKIP:
            seg = "\n".join(lines[node.lineno - 1:node.end_lineno])
            args = [a.arg for a in node.args.args]
            out.append({
                "name": node.name,
                "src": textwrap.dedent(seg).rstrip() + "\n",
                "args": args,
                "body_names": {n.id for n in ast.walk(node)
                               if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)},
            })
    return out


def fix_arg(src, args, body_names):
    """Ham khai bao 1 tham so nhung body lai dung ten khac -> chen alias."""
    if not args:
        return src
    arg = args[0]
    other = None
    if arg == "sdt" and "phone" in body_names:
        other = "phone"
    elif arg == "phone" and "sdt" in body_names:
        other = "sdt"
    if not other:
        return src
    lines = src.split("\n")
    # tim dong def va dong dau tien cua than ham
    for i, ln in enumerate(lines):
        if ln.lstrip().startswith("def "):
            indent = " " * (len(ln) - len(ln.lstrip()) + 4)
            lines.insert(i + 1, f"{indent}{other} = {arg}  # fix: alias tham so")
            break
    return "\n".join(lines)


def main():
    buckets = []
    used = set()
    for tag, path in SRC:
        for fn in collect(path):
            name = fn["name"]
            final = name
            if final in used:
                final = f"{name}_{tag}"
                n = 2
                while final in used:
                    final = f"{name}_{tag}{n}"
                    n += 1
            used.add(final)
            src = fn["src"]
            if final != name:
                src = src.replace(f"def {name}(", f"def {final}(", 1)
            src = fix_arg(src, fn["args"], fn["body_names"])
            buckets.append({"tag": tag, "key": final, "src": src})

    header = '''# -*- coding: utf-8 -*-
"""
ASN SMS BOT - tap hop API (sinh tu dong tu smsv1.py + smsv2.py)

Moi ham nhan 1 tham so: so dien thoai (dang 0xxxxxxxxx).
Ham in ra ket qua; runner.py bat stdout de phan loai THANH CONG / THAT BAI.
File nay KHONG tu chay gi khi import.
"""
import base64
import hashlib
import json
import os
import random
import re
import time
import uuid

import requests

DEFAULT_TIMEOUT = float(os.environ.get("API_TIMEOUT", "20"))

_post, _get, _options = requests.post, requests.get, requests.options


def _wrap(fn):
    def inner(*a, **kw):
        kw.setdefault("timeout", DEFAULT_TIMEOUT)
        return fn(*a, **kw)
    return inner


requests.post = _wrap(_post)
requests.get = _wrap(_get)
requests.options = _wrap(_options)

try:
    requests.packages.urllib3.disable_warnings()
except Exception:
    pass


'''

    body = []
    for b in buckets:
        body.append("# ---- [%s] %s ----\n%s\n" % (b["tag"], b["key"], b["src"]))

    registry = ["\n\nREGISTRY = [\n"]
    for b in buckets:
        registry.append('    ("%s", %s),\n' % (b["key"], b["key"]))
    registry.append("]\n\nNAMES = [k for k, _ in REGISTRY]\nFUNCS = dict(REGISTRY)\n\n\n")
    registry.append('''def get(name):
    """Lay ham theo ten, tra ve None neu khong co."""
    return FUNCS.get(name)


def total():
    return len(REGISTRY)
''')

    out = header + "\n".join(body) + "".join(registry)
    dst = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "apis.py")
    with open(dst, "w", encoding="utf-8") as f:
        f.write(out)
    print("wrote", dst)
    print("apis:", len(buckets))
    for b in buckets:
        print("  -", b["key"])


if __name__ == "__main__":
    main()
