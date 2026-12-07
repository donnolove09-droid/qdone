# -*- coding: utf-8 -*-
"""
router.py - chon API nao se chay cho 1 so dien thoai cu the.

    from router import pick
    targets = pick(num)                    # auto theo quoc gia
    targets = pick(num, only=["twilio"])   # chi dinh
    targets = pick(num, mode="vn-free")    # chi dung 124 endpoint cu (VN)
"""
from __future__ import annotations

import apis
import health
import intl_apis
import keys

MODES = ("auto", "intl", "vn-free", "all")


def _bind(fn, arg):
    def run():
        return fn(arg)
    run.__name__ = getattr(fn, "__name__", "api")
    return run


def pick(num, only=None, mode="auto"):
    """
    Tra ve [(name, callable)] da bind san tham so.
    num: countries.Num
    """
    data = health.data()
    out = []

    if only:
        for name in only:
            if name in intl_apis.FUNCS:
                p = intl_apis.BY_NAME[name]
                if not p.configured():
                    continue
                out.append((name, _bind(intl_apis.FUNCS[name], num)))
            fn = apis.get(name)
            if fn:
                out.append((name, _bind(fn, num.national)))
        return out

    want_intl = mode in ("auto", "intl", "all")
    want_vn = mode in ("auto", "vn-free", "all") and num.country == "VN"

    intl_hits = []
    if want_intl:
        for p in intl_apis.PROVIDERS:
            if not p.covers(num.country):
                continue
            if not p.configured():
                continue
            if health.is_dead(p.name, data):
                continue
            # gateway dung rieng cho nuoc nay duoc uu tien hon gateway toan cau
            bonus = 0 if "*" in p.countries else 10
            intl_hits.append((health.score(p.name, data) + bonus, p.name))
    intl_hits.sort(reverse=True)

    for _s, name in intl_hits:
        out.append((name, _bind(intl_apis.FUNCS[name], num)))

    if want_vn:
        vn = []
        for name, fn in apis.REGISTRY:
            if health.is_dead(name, data):
                continue
            vn.append((health.score(name, data), name, fn))
        vn.sort(key=lambda x: (-x[0], x[1]))
        for _s, name, fn in vn:
            out.append((name, _bind(fn, num.national)))

    return out


def explain(num, only=None, mode="auto"):
    """Tra ve (so_api, so_intl_da_cau_hinh, so_api_cu, ghi_chu) de bot bao cao."""
    data = health.data()
    intl_ok = [p.name for p in intl_apis.PROVIDERS
               if p.covers(num.country) and p.configured() and not health.is_dead(p.name, data)]
    intl_all = [p.name for p in intl_apis.PROVIDERS if p.covers(num.country)]
    vn_live = 0
    if num.country == "VN":
        vn_live = len([1 for n, _f in apis.REGISTRY if not health.is_dead(n, data)])
    targets = pick(num, only=only, mode=mode)
    return {
        "total": len(targets),
        "intl_configured": intl_ok,
        "intl_available": intl_all,
        "vn_live": vn_live,
        "country": num.country,
    }
