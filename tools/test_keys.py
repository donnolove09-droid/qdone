# -*- coding: utf-8 -*-
"""Test khoa key + web admin (khong gui tin nao ra ngoai)."""
import json
import os
import sys
import threading
import time
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

TMP = tempfile.mkdtemp(prefix="asn-test-")
os.environ["DATA_DIR"] = TMP
os.environ["BOT_TOKEN"] = "0:test"
os.environ["ADMIN_PASSWORD"] = "testpass123"
os.environ["ADMIN_IDS"] = "111"

import requests
import store
import admin
from http.server import ThreadingHTTPServer

store.init()
PORT = 8899
srv = ThreadingHTTPServer(("127.0.0.1", PORT), __import__("bot").Health)
threading.Thread(target=srv.serve_forever, daemon=True).start()
time.sleep(0.4)

BASE = "http://127.0.0.1:%d" % PORT
FAIL = []


def check(name, cond, extra=""):
    print(("OK   " if cond else "FAIL ") + name + ("  " + str(extra) if extra else ""))
    if not cond:
        FAIL.append(name)


# ---------------------------------------------------------------- store flow
codes = store.create(count=3, hours=24, note="test")
check("tao 3 key", len(codes) == 3 and len(set(codes)) == 3, codes)
k1, k2, k3 = codes
check("key dung format", k1.startswith("ASN-") and k1.count("-") == 3, k1)

st, row = store.activate(k1, 5001, "User A")
check("kich hoat lan dau", st == "ok" and row["bound_uid"] == 5001, st)
check("con ~24h", 23.9 < (row["expires_at"] - time.time()) / 3600 <= 24.01)
check("session tim thay", store.session(5001) is not None)
check("session nguoi khac khong co", store.session(5002) is None)

st2, _ = store.activate(k1, 5001, "User A")
check("nhap lai key cua minh = ok", st2 == "ok", st2)

st3, _ = store.activate(k1, 5002, "User B")
check("nguoi khac dung key = other", st3 == "other", st3)

st4, _ = store.activate("ASN-XXXX-XXXX-XXXX", 5001, "User A")
check("key sai = bad", st4 == "bad", st4)

# het han
conn = store._connect()
conn.execute("UPDATE keys SET expires_at=? WHERE key=?", (time.time() - 5, k1))
conn.commit()
conn.close()
check("het han => session None", store.session(5001) is None)
st5, _ = store.activate(k1, 5001, "User A")
check("nhap lai key het han = expired", st5 == "expired", st5)

# reset => dung lai duoc
store.reset(k1)
st6, row6 = store.activate(k1, 5001, "User A")
check("reset xong kich hoat lai duoc", st6 == "ok" and row6["bound_uid"] == 5001, st6)

# gia han
before = store.get(k1)["expires_at"]
store.extend(k1, 24)
after = store.get(k1)["expires_at"]
check("gia han +24h", abs((after - before) - 86400) < 5, after - before)

# chan
store.set_blocked(k1, True)
check("chan => mat session", store.session(5001) is None)
st7, _ = store.activate(k1, 5001, "User A")
check("key bi chan = blocked", st7 == "blocked", st7)
store.set_blocked(k1, False)

# regen
old = store.get(k1)["key"]
new = store.regen(old)["key"]
check("doi ma key", new != old and store.get(old) is None and store.get(new) is not None, new)

# ---------------------------------------------------------------- admin http
s = requests.Session()
r = s.get(BASE + "/")
check("trang admin tra HTML", r.status_code == 200 and "ASN KEY ADMIN" in r.text)

r = s.get(BASE + "/api/keys")
check("chua login = 401", r.status_code == 401, r.status_code)

r = s.post(BASE + "/api/login", json={"password": "sai"})
check("sai mat khau = 401", r.status_code == 401, r.status_code)

r = s.post(BASE + "/api/login", json={"password": "testpass123"})
check("login dung", r.status_code == 200 and r.json().get("ok"), r.text[:120])

r = s.get(BASE + "/api/keys")
data = r.json()
check("list keys", r.status_code == 200 and len(data["keys"]) == 3, len(data.get("keys", [])))
check("stats co du lieu", data["stats"]["total"] == 3, data["stats"])

r = s.post(BASE + "/api/create", json={"count": 2, "hours": 48, "note": "khach B"})
made = r.json().get("keys", [])
check("tao qua web", len(made) == 2, made)
check("han 48h", abs(store.get(made[0])["duration"] - 48) < 0.01)

r = s.post(BASE + "/api/action", json={"key": made[0], "action": "extend", "hours": 24})
check("gia han qua web", r.json()["key"]["duration"] == 72, r.json()["key"]["duration"])

r = s.post(BASE + "/api/action", json={"key": made[0], "action": "block"})
check("chan qua web", r.json()["key"]["status"] == "blocked", r.json()["key"]["status"])

r = s.post(BASE + "/api/action", json={"key": made[0], "action": "unblock"})
check("mo chan qua web", r.json()["key"]["status"] == "unused", r.json()["key"]["status"])

r = s.post(BASE + "/api/action", json={"key": made[0], "action": "delete"})
check("xoa qua web", r.json()["ok"] and store.get(made[0]) is None)

r = s.get(BASE + "/api/export")
check("export json", r.status_code == 200 and "keys" in r.json(), r.headers.get("content-disposition"))

r = s.post(BASE + "/api/logout", json={})
r = s.get(BASE + "/api/keys")
check("logout xong = 401", r.status_code == 401, r.status_code)

# rate limit login
s2 = requests.Session()
codes_http = []
for _ in range(14):
    codes_http.append(s2.post(BASE + "/api/login", json={"password": "x"}).status_code)
check("chong brute force (429)", 429 in codes_http, codes_http[-3:])

print("\n=== %d FAIL ===" % len(FAIL))
if FAIL:
    print(FAIL)
    sys.exit(1)
print("TAT CA PASS")
