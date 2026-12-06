# -*- coding: utf-8 -*-
"""Test logic runner bang API GIA (khong cham vao apis.py that)."""
import sys
import types

stub = types.ModuleType("apis")


def fake_ok(p):
    print("[x] SPAM THÀNH CÔNG")


def fake_fail(p):
    print("[x] SPAM THẤT BẠI")


def fake_err(p):
    raise ValueError("boom")


def fake_quiet(p):
    pass


stub.REGISTRY = [("ok", fake_ok), ("fail", fake_fail), ("err", fake_err), ("quiet", fake_quiet)]
stub.get = lambda n: dict(stub.REGISTRY).get(n)
stub.NAMES = [n for n, _ in stub.REGISTRY]
stub.total = lambda: len(stub.REGISTRY)
sys.modules["apis"] = stub

sys.path.insert(0, ".")
import runner  # noqa: E402

# --- phone
cases = {
    "09877111111": "09877111111",   # vi du cua user (11 so)
    "0987711111": "0987711111",     # 10 so chuan
    "+84987711111": "0987711111",
    "84987711111": "0987711111",
    "987711111": "0987711111",
    "098 771 1111": "0987711111",
    "12345": None,
    "0111111111": "0111111111",  # so co dinh VN van chap nhan
}
for raw, want in cases.items():
    got = runner.normalize_phone(raw)
    # tu v3 normalize_phone tra ve countries.Num (None neu sai)
    assert (got.national if got else None) == want, (raw, got, want)
print("phone OK")

# --- job 2 vong
rounds_seen = []
job = runner.Job(phone="09877111111", rounds=2, delay=0.2, workers=4)
runner.run_job(job, on_round=lambda j: rounds_seen.append(j.ended))
print("counts:", job.counts)
assert job.counts == {"ok": 2, "fail": 2, "err": 2, "sent": 2}, job.counts
assert rounds_seen == [1, 2], rounds_seen
assert job.finished_at and job.elapsed > 0
print("job OK", "per_api=", job.per_api)

# --- cancel
job2 = runner.Job(phone="09877111111", rounds=50, delay=0.1, workers=4)
import threading  # noqa: E402
t = threading.Thread(target=runner.run_job, args=(job2, lambda j: j.cancel() if j.ended == 1 else None))
t.start()
t.join(10)
assert not job2.running
assert job2.ended <= 2, job2.ended
print("cancel OK, ended at", job2.ended)

# --- stats
rows = runner.top_stats()
assert rows
print("stats OK", rows[0])

# --- only subset
job3 = runner.Job(phone="09877111111", rounds=1, delay=0, workers=2, only=["ok"])
runner.run_job(job3)
assert job3.counts["ok"] == 1 and job3.counts["fail"] == 0
print("only OK")

print("\nALL TESTS PASSED")
