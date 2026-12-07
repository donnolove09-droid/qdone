# -*- coding: utf-8 -*-
"""
runner.py - bo dieu phoi: chay song song nhieu API, dem ket qua, ho tro huy giua chung.

Dung:
    from runner import Job, run_job
    job = Job(phone="09877111111", rounds=3, delay=1.0)
    run_job(job, on_round=print)
"""
from __future__ import annotations

import io
import os
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import apis
import countries
import health
import router

# ---------------------------------------------------------------- stdout proxy
class _ThreadStdout:
    """Moi thread co buffer rieng khi dang goi API, khong tron lan voi nhau."""

    def __init__(self, real):
        self._real = real
        self._local = threading.local()

    def write(self, s):
        buf = getattr(self._local, "buf", None)
        if buf is not None:
            buf.write(s)
        else:
            self._real.write(s)
        return len(s)

    def flush(self):
        if getattr(self._local, "buf", None) is None:
            try:
                self._real.flush()
            except Exception:
                pass

    def __getattr__(self, item):
        return getattr(self._real, item)


_IS_PROXY = isinstance(sys.stdout, _ThreadStdout)
if not _IS_PROXY:
    sys.stdout = _ThreadStdout(sys.stdout)  # type: ignore[assignment]

# ------------------------------------------------------------------ ket qua
OK_MARKS = ("thành công", "thanh cong", "thành công", "success", "thành công", "✅", "da gui", "đã gửi")
FAIL_MARKS = ("thất bại", "that bai", "thất bại", "fail", "thất bại", "lỗi", "loi", "error", "không thành công", "❌")

_STATUS = {"ok": 0, "fail": 0, "err": 0, "sent": 0, "last": ""}
_LOCK = threading.Lock()
GLOBAL_STATS = {}  # api name -> dict


def _classify(text: str) -> str:
    low = text.lower()
    if any(m in low for m in FAIL_MARKS):
        return "fail"
    if any(m in low for m in OK_MARKS):
        return "ok"
    return "sent"


def _call(fn):
    proxy = sys.stdout
    buf = io.StringIO()
    started = time.time()
    proxy._local.buf = buf  # type: ignore[attr-defined]
    try:
        fn()
        out = buf.getvalue()
        status = _classify(out)
        detail = out.strip().splitlines()[-1][:160] if out.strip() else ""
    except Exception as exc:  # noqa: BLE001
        status = "err"
        detail = ("%s: %s" % (type(exc).__name__, exc))[:160]
    finally:
        proxy._local.buf = None  # type: ignore[attr-defined]
    return status, detail, time.time() - started


def normalize_phone(raw):
    """Nhan moi dinh dang: 0987..., +84987..., 84987..., +8613..., +1202...

    Tra ve countries.Num hoac None neu sai.
    """
    return countries.parse(raw)


# ----------------------------------------------------------------------- Job
class Job:
    _seq = 0

    def __init__(self, phone, rounds=1, delay=1.0, workers=40, only=None, owner=None, mode="auto", hits=1):
        Job._seq += 1
        self.id = Job._seq
        if isinstance(phone, countries.Num):
            self.num = phone
        else:
            self.num = countries.parse(phone)
        self.phone = self.num.display if self.num else str(phone)
        self.country = self.num.country if self.num else "?"
        self.mode = mode if mode in router.MODES else "auto"
        self.rounds = max(1, min(int(rounds or 1), 500))
        self.delay = max(0.0, float(delay if delay is not None else 1.0))
        self.workers = max(1, min(int(workers or 40), 150))
        # hits = so lan goi moi API trong 1 vong (spam nhieu tin / API / vong)
        self.hits = max(1, min(int(hits or 1), 100))
        self.only = list(only) if only else None
        self.owner = owner
        self.ended = 0
        self.cancelled = False
        self.running = False
        self.started_at = None
        self.finished_at = None
        self.counts = {"ok": 0, "fail": 0, "err": 0, "sent": 0}
        self.per_api = {}
        self.dead = set()      # API fail 3 lan lien tiep -> bo qua cho cac vong sau
        self.streak = {}
        self.error = None

    # danh sach API se dung
    def targets(self):
        if not self.num:
            return []
        return router.pick(self.num, only=self.only, mode=self.mode)

    def cancel(self):
        self.cancelled = True

    def total_requests(self):
        """Tong so request se ban ra: API x hits x vong."""
        try:
            return len(self.targets()) * self.hits * self.rounds
        except Exception:
            return 0

    def planned(self):
        """So request con lai (da tru API chet)."""
        return max(0, len(self.targets()) - len(self.dead)) * self.hits * self.rounds

    @property
    def elapsed(self):
        if not self.started_at:
            return 0.0
        end = self.finished_at or time.time()
        return end - self.started_at

    def summary(self):
        c = self.counts
        done = c["ok"] + c["fail"] + c["err"] + c["sent"]
        return ("Job #%s | %s\nVong: %s/%s | %s lan/API/vong\n"
                "OK %s | FAIL %s | ERR %s | SENT %s\n"
                "Tong request: %s | %.1fs") % (
            self.id, self.phone, self.ended, self.rounds, self.hits,
            c["ok"], c["fail"], c["err"], c["sent"], done, self.elapsed)


def run_job(job: Job, on_round=None, on_api=None):
    """Chay job dong bo (goi tu thread rieng). on_round(job) sau moi vong."""
    targets = job.targets()
    if not targets:
        job.error = "khong co API nao"
        return job

    job.running = True
    job.started_at = time.time()
    try:
        for rnd in range(1, job.rounds + 1):
            if job.cancelled:
                break
            active = [(n, f) for n, f in targets if n not in job.dead]
            if not active:
                job.error = "tat ca API deu chet"
                break
            workers = min(job.workers, max(1, len(active) * job.hits))
            # moi API duoc goi job.hits lan trong vong nay
            tasks = []
            for name, fn in active:
                for _ in range(job.hits):
                    tasks.append((name, fn))
            with ThreadPoolExecutor(max_workers=workers) as pool:
                futs = {pool.submit(_call, fn): name for name, fn in tasks}
                for fut in as_completed(futs):
                    name = futs[fut]
                    try:
                        status, detail, cost = fut.result()
                    except Exception as exc:  # noqa: BLE001
                        status, detail, cost = "err", str(exc)[:160], 0.0
                    try:
                        health.record(name, status, detail)
                    except Exception:
                        pass
                    with _LOCK:
                        job.counts[status] = job.counts.get(status, 0) + 1
                        slot = job.per_api.setdefault(name, {"ok": 0, "fail": 0, "err": 0, "sent": 0, "last": ""})
                        slot[status] = slot.get(status, 0) + 1
                        if detail:
                            slot["last"] = detail
                        g = GLOBAL_STATS.setdefault(name, {"ok": 0, "fail": 0, "err": 0, "sent": 0, "last": ""})
                        g[status] = g.get(status, 0) + 1
                        if detail:
                            g["last"] = detail
                        # API chet lien tuc -> loai khoi cac vong sau
                        if status in ("fail", "err"):
                            job.streak[name] = job.streak.get(name, 0) + 1
                            if job.streak[name] >= 3:
                                job.dead.add(name)
                        else:
                            job.streak[name] = 0
                    if on_api:
                        try:
                            on_api(job, name, status, detail)
                        except Exception:
                            pass
            job.ended = rnd
            if on_round:
                try:
                    on_round(job)
                except Exception:
                    pass
            if rnd < job.rounds and not job.cancelled and job.delay:
                # delay co the bi cat ngan khi cancel
                step = 0.1
                wait = job.delay
                while wait > 0 and not job.cancelled:
                    time.sleep(min(step, wait))
                    wait -= step
    finally:
        job.running = False
        job.finished_at = time.time()
        try:
            health.flush()
        except Exception:
            pass
    return job


def top_stats(limit=10):
    """Bang xep hang API theo so lan OK."""
    rows = []
    for name, s in GLOBAL_STATS.items():
        total = s["ok"] + s["fail"] + s["err"] + s["sent"]
        if total:
            rows.append((name, s["ok"], s["fail"], s["err"], s["sent"], total))
    rows.sort(key=lambda r: (r[1], -r[2]), reverse=True)
    return rows[:limit]
