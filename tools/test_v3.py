#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
test_v3.py - kiem tra phan moi: quoc gia, router, health, runner (khong gui tin that)

    python3 tools/test_v3.py
"""
import os
import sys
import tempfile
import time

os.environ.setdefault("DATA_DIR", tempfile.mkdtemp(prefix="asn-v3-"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import countries
import health
import intl_apis
import router
import runner

PASS = []
FAIL = []


def chk(name, cond, info=""):
    (PASS if cond else FAIL).append(name)
    print(("  ✅ " if cond else "  ❌ ") + name + (("  " + str(info)) if info else ""))


print("== 1. parse so dien thoai ==")
cases = {
    "09877111111": ("VN", "+849877111111"),
    "+84987711111": ("VN", "+84987711111"),
    "+8613800138000": ("CN", "+8613800138000"),
    "8613800138000": ("CN", "+8613800138000"),
    "12025550123": ("US", "+12025550123"),
    "+79161234567": ("RU", "+79161234567"),
    "+66812345678": ("TH", "+66812345678"),
    "+5511987654321": ("BR", "+5511987654321"),
    "+971501234567": ("AE", "+971501234567"),
    "+819012345678": ("JP", "+819012345678"),
}
for raw, (iso, e164) in cases.items():
    n = countries.parse(raw)
    chk("parse %s" % raw, n is not None and n.country == iso and n.e164 == e164,
        n and (n.country, n.e164))

for bad in ["", "abc", "12", "+84", "0000"]:
    chk("reject %r" % bad, countries.parse(bad) is None)

print("\n== 2. router theo nuoc ==")
os.environ.update({"TWILIO_SID": "ACfake", "TWILIO_TOKEN": "fake", "TWILIO_FROM": "+12025550100",
                   "ALIYUN_KEY_ID": "fake", "ALIYUN_SECRET": "fake", "ALIYUN_SIGN": "ASN",
                   "ALIYUN_TEMPLATE": "SMS_1", "SPEEDSMS_TOKEN": "fake",
                   "SMSRU_API_ID": "fake", "ZENVIA_TOKEN": "fake", "THAIBULKSMS_API_KEY": "k",
                   "THAIBULKSMS_API_SECRET": "s"})
import keys
keys._CACHE.update({"file": None, "mtime": 0, "data": {}})
intl_apis.keys = keys

pairs = {"+8613800138000": "aliyun", "+79161234567": "smsru",
         "+5511987654321": "zenvia", "+66812345678": "thaibulksms"}
for raw, must_have in pairs.items():
    n = countries.parse(raw)
    names = [t[0] for t in router.pick(n)]
    chk("route %s co %s" % (raw, must_have), must_have in names, names[:4])

n = countries.parse("+8613800138000")
names = [t[0] for t in router.pick(n)]
chk("gateway noi dia xep truoc gateway toan cau", names[0] == "aliyun", names[:3])

vn = countries.parse("09877111111")
vn_names = [t[0] for t in router.pick(vn)]
chk("so VN co ca API noi dia", "tv360" in vn_names and len(vn_names) > 50, len(vn_names))
chk("mode=intl chi lay gateway quoc te",
    all(x not in vn_names or x in intl_apis.FUNCS for x in [t[0] for t in router.pick(vn, mode="intl")]))
chk("mode=vn-free chi lay API cu",
    "twilio" not in [t[0] for t in router.pick(vn, mode="vn-free")])

print("\n== 3. runner voi gateway gia (khong gui tin that) ==")
p = intl_apis.BY_NAME["twilio"]
orig = p.send
p.send = lambda n, c: (True, "fake-ok")
try:
    job = runner.Job(phone="+12025550123", rounds=2, delay=0, workers=4, only=["twilio"])
    runner.run_job(job)
    chk("job chay 2 vong, 2 lan OK", job.counts["ok"] == 2, job.counts)
    chk("job hien thi dung so", job.phone == "+12025550123", job.phone)
    chk("job biet quoc gia", job.country == "US", job.country)

    p.send = lambda n, c: (False, "fake-fail")
    job2 = runner.Job(phone="+12025550123", rounds=1, delay=0, workers=2, only=["twilio"])
    runner.run_job(job2)
    chk("ket qua that bai duoc dem la FAIL", job2.counts["fail"] == 1, job2.counts)

    def boom(n, c):
        raise RuntimeError("no route to host")
    p.send = boom
    job3 = runner.Job(phone="+12025550123", rounds=1, delay=0, workers=2, only=["twilio"])
    runner.run_job(job3)
    chk("exception duoc dem la ERR", job3.counts["err"] == 1, job3.counts)
finally:
    p.send = orig

print("\n== 4. health score ==")
health.flush()
data = health.data()
e = data.get("twilio", {})
chk("da ghi nhan ok", e.get("ok", 0) >= 2, e.get("ok"))
chk("score twilio giam sau khi fail/err", health.score("twilio") < 5, health.score("twilio"))
chk("is_dead mac dinh False", health.is_dead("tv360") is False)

data["ghost"] = {"ok": 0, "fail": 0, "err": 0, "sent": 0, "reachable": False}
chk("domain chet -> is_dead True", health.is_dead("ghost") is True)

print("\n== 5. cau hinh gateway ==")
chk("twilio du field -> configured", keys.configured("twilio") is True)
chk("gateway thieu key -> khong configured", keys.configured("plivo") is False)
chk("missing liet ke field thieu", keys.missing("plivo") == ["auth_id", "auth_token"],
    keys.missing("plivo"))
chk("tong gateway >= 25", intl_apis.total() >= 25, intl_apis.total())

print("\n" + "=" * 46)
print("PASS %d / FAIL %d" % (len(PASS), len(FAIL)))
if FAIL:
    print("FAIL:", FAIL)
sys.exit(1 if FAIL else 0)
