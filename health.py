# -*- coding: utf-8 -*-
"""
health.py - do "api nao con song" va cham diem tung API.

2 viec:
  1. probe_intl()   : goi endpoint kiem tra tai khoan cua gateway (khong gui tin nhan)
                      -> biet key con dung, con tien hay khong
  2. probe_builtin(): rut domain tu source cua 124 API cu, HEAD/GET domain
                      -> biet domain con song hay da chet

Diem (score) = ok*3 - fail - err*2, dung de uu tien API chay truoc.
Luu o DATA_DIR/health.json
"""
from __future__ import annotations

import inspect
import json
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import requests

import apis
import intl_apis
import keys

T = 8
_LOCK = threading.Lock()
_CACHE = {"path": None, "mtime": 0, "data": {}}

_HOST_RE = re.compile(r"https?://([A-Za-z0-9\.\-]+)")


def _path():
    d = os.environ.get("DATA_DIR", "").strip() or os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "data")
    try:
        os.makedirs(d, exist_ok=True)
    except OSError:
        d = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(d, "health.json")


def _load(force=False):
    p = _path()
    try:
        m = os.path.getmtime(p)
    except OSError:
        m = 0
    with _LOCK:
        if not force and _CACHE["path"] == p and _CACHE["mtime"] == m:
            return _CACHE["data"]
    data = {}
    if m:
        try:
            data = json.load(open(p, encoding="utf-8"))
        except Exception:
            data = {}
    with _LOCK:
        _CACHE.update({"path": p, "mtime": m, "data": data})
    return data


def save(data):
    p = _path()
    tmp = p + ".tmp"
    try:
        json.dump(data, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        os.replace(tmp, p)
    except Exception:
        pass
    with _LOCK:
        _CACHE.update({"path": p, "mtime": 0, "data": data})


def entry(data, name):
    return data.setdefault(name, {"ok": 0, "fail": 0, "err": 0, "sent": 0,
                                  "reachable": None, "probe_ok": None,
                                  "probe_msg": "", "probe_ts": 0, "last": ""})


_MEM = {"data": None}
_DIRTY = [0]


def _mem():
    if _MEM["data"] is None:
        _MEM["data"] = _load(force=True)
    return _MEM["data"]


def data():
    """Du lieu diem hien tai (co ca phan chua flush)."""
    return _mem()


def record(name, status, detail=""):
    """Ghi ket qua 1 lan goi that (tu runner). Buffer trong RAM, flush dinh ky."""
    data = _mem()
    with _LOCK:
        e = entry(data, name)
        if status in e:
            e[status] = e.get(status, 0) + 1
        if detail:
            e["last"] = detail[:120]
        e["ts"] = int(time.time())
        _DIRTY[0] += 1
        need = _DIRTY[0] >= 20
    if need:
        flush()


def flush():
    with _LOCK:
        _DIRTY[0] = 0
        data = _MEM["data"]
    if data is not None:
        save(data)


def score(name, data=None):
    data = data or _mem()
    e = data.get(name)
    if not e:
        return 0.0
    s = e.get("ok", 0) * 3.0 - e.get("fail", 0) * 1.0 - e.get("err", 0) * 2.0
    if e.get("probe_ok") is True:
        s += 5
    if e.get("probe_ok") is False:
        s -= 25
    if e.get("reachable") is False:
        s -= 20
    return s


def is_dead(name, data=None):
    """Domain da chet hoac key sai -> loai khoi danh sach chay."""
    data = data or _mem()
    e = data.get(name)
    if not e:
        return False
    if e.get("reachable") is False:
        return True
    if e.get("probe_ok") is False and (time.time() - e.get("probe_ts", 0)) < 7 * 86400:
        return True
    return False


# ---------------------------------------------------------------- intl probe
def probe_intl(only=None):
    """Kiem tra tung gateway da cau hinh. Tra ve list (name, ok, msg)."""
    out = []
    data = _load()
    targets = [p for p in intl_apis.PROVIDERS if p.configured()]
    if only:
        targets = [p for p in targets if p.name in only]
    for p in targets:
        if not p.probe:
            e = entry(data, p.name)
            e["probe_msg"] = "chưa có cách kiểm tra (sẽ biết sau lần gửi đầu)"
            e["probe_ts"] = int(time.time())
            e["probe_ok"] = None
            out.append((p.name, None, e["probe_msg"]))
            continue
        try:
            ok, msg = p.probe(keys.get(p.name))
        except Exception as exc:  # noqa: BLE001
            ok, msg = False, "%s: %s" % (type(exc).__name__, str(exc)[:80])
        e = entry(data, p.name)
        e["probe_ok"] = ok
        e["probe_msg"] = str(msg)[:150]
        e["probe_ts"] = int(time.time())
        out.append((p.name, ok, e["probe_msg"]))
    save(data)
    return out


# ------------------------------------------------------------- builtin probe
def host_of(fn):
    try:
        src = inspect.getsource(fn)
    except Exception:
        return None
    m = _HOST_RE.search(src)
    return m.group(1).lower() if m else None


_HOSTS = None


def builtin_hosts():
    """name -> domain (cache)."""
    global _HOSTS
    if _HOSTS is None:
        _HOSTS = {}
        for name, fn in apis.REGISTRY:
            h = host_of(fn)
            if h:
                _HOSTS[name] = h
    return _HOSTS


def _ping(host):
    for scheme in ("https", "http"):
        try:
            r = requests.get("%s://%s/" % (scheme, host), timeout=T,
                             allow_redirects=False,
                             headers={"user-agent": "Mozilla/5.0"})
            return True, "HTTP %s" % r.status_code
        except requests.exceptions.SSLError:
            continue
        except Exception as exc:  # noqa: BLE001
            err = type(exc).__name__
            if scheme == "http":
                return False, err
    return False, "SSL/connect"


def probe_builtin(limit=None, workers=16):
    """Kiem tra domain cua cac API cu con song khong."""
    hosts = builtin_hosts()
    data = _load()
    by_host = {}
    for name, host in hosts.items():
        by_host.setdefault(host, []).append(name)

    uniq = sorted(by_host)
    if limit:
        uniq = uniq[:limit]

    results = {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futs = {pool.submit(_ping, h): h for h in uniq}
        for fut in futs:
            h = futs[fut]
            try:
                ok, msg = fut.result()
            except Exception as exc:  # noqa: BLE001
                ok, msg = False, type(exc).__name__
            results[h] = (ok, msg)

    now = int(time.time())
    up = down = 0
    for host, (ok, msg) in results.items():
        for name in by_host[host]:
            e = entry(data, name)
            e["reachable"] = ok
            e["probe_msg"] = msg
            e["probe_ts"] = now
        up += 1 if ok else 0
        down += 0 if ok else 1
    save(data)
    return {"hosts": len(results), "up": up, "down": down, "results": results}


def summary():
    data = _load()
    rows = []
    for name, _fn in apis.REGISTRY:
        e = data.get(name, {})
        rows.append((name, e.get("reachable"), score(name, data),
                     e.get("ok", 0), e.get("fail", 0), e.get("err", 0)))
    return rows
