# -*- coding: utf-8 -*-
import os, sys
os.environ.setdefault("DATA_DIR", "/tmp/asn-test-data")
sys.path.insert(0, os.getcwd())
import runner, countries

CALLS = {}
def ok1():
    CALLS["ok1"] = CALLS.get("ok1",0)+1
    print("thành công")
def ok2():
    CALLS["ok2"] = CALLS.get("ok2",0)+1
    print("success")
def dead():
    CALLS["dead"] = CALLS.get("dead",0)+1
    print("thất bại")
def boom():
    CALLS["boom"] = CALLS.get("boom",0)+1
    raise ValueError("connection reset")

fake = [("ok1", ok1), ("ok2", ok2), ("dead", dead), ("boom", boom)]
runner.router.pick = lambda num, only=None, mode="auto": fake

num = countries.parse("09877111111")
job = runner.Job(phone=num, rounds=3, delay=0.2, hits=3, workers=20)
rounds_seen = []
runner.run_job(job, on_round=lambda j: rounds_seen.append((j.ended, dict(j.counts), len(j.dead), sorted(j.dead))))

print("\n== per-API ==")
for k in sorted(job.per_api):
    print(k, job.per_api[k])
print("\n== totals ==", job.counts)
print("dead:", sorted(job.dead), "| streak:", job.streak)
print("rounds:", rounds_seen)
print("calls:", CALLS)
print("elapsed %.2fs" % job.elapsed)

# ky vong: vong1 = 4 api x 3 = 12 (ok 6, fail 3, err 3)
# vong2: dead+boom da chet (3 fail/err lien tiep) -> con 2 api x 3 = 6 ok
# vong3: nhu vong2 = 6 ok  => tong ok 18
assert job.counts["ok"] == 18, job.counts
assert job.counts["fail"] == 3, job.counts
assert job.counts["err"] == 3, job.counts
assert set(job.dead) == {"dead", "boom"}, job.dead
assert CALLS["ok1"] == 9 and CALLS["ok2"] == 9, CALLS
print("\nTEST_1 PASSED: 3 tin/API/vong, API chet tu loai sau vong 1")

# test hits=1 rounds=1 baseline
CALLS.clear()
job2 = runner.Job(phone=num, rounds=1, delay=0, hits=1, workers=10)
runner.run_job(job2)
assert job2.counts["ok"] == 2 and job2.counts["fail"] == 1 and job2.counts["err"] == 1, job2.counts
print("TEST_2 PASSED: hits=1 -> 4 request/vong")

# test cancel giua chung
import threading, time
job3 = runner.Job(phone=num, rounds=50, delay=0.3, hits=2, workers=10)
t = threading.Thread(target=runner.run_job, args=(job3,)); t.start()
time.sleep(0.8); job3.cancel(); t.join(timeout=10)
assert not job3.running and job3.ended < 50, (job3.running, job3.ended)
print("TEST_3 PASSED: cancel dung giua chung tai vong", job3.ended)

# test total_requests
job4 = runner.Job(phone=num, rounds=5, hits=4)
assert job4.total_requests() == 4*4*5, job4.total_requests()
print("TEST_4 PASSED: total_requests =", job4.total_requests())
