# -*- coding: utf-8 -*-
"""
store.py - kho key + phien su dung (SQLite, khong can ORM).

Quy tac:
  - Moi key = 1 nguoi dung Telegram (binding khi kich hoat lan dau)
  - Key bat dau dem gio tu luc nhap lan dau, het han sau `duration` gio (mac dinh 24h)
  - Het han => phai nhap key MOI
  - Admin co the tao / gia han / reset / doi ma / chan / xoa qua web
"""
from __future__ import annotations

import json
import os
import secrets
import sqlite3
import threading
import time

DB_PATH = os.environ.get("KEYS_DB") or os.path.join(
    os.environ.get("DATA_DIR", "."), "keys.db")
DEFAULT_HOURS = float(os.environ.get("KEY_HOURS", "24") or 24)
ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"   # bo I,O,0,1 cho de doc
_LOCK = threading.RLock()


# ------------------------------------------------------------------ helpers
def _connect():
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL")
    except sqlite3.Error:
        pass
    return conn


def init():
    path = os.path.abspath(DB_PATH)
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    conn = _connect()
    try:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS keys (
                key           TEXT PRIMARY KEY,
                duration      REAL NOT NULL,
                created_at    REAL NOT NULL,
                activated_at  REAL,
                expires_at    REAL,
                bound_uid     INTEGER,
                bound_name    TEXT,
                blocked       INTEGER NOT NULL DEFAULT 0,
                uses          INTEGER NOT NULL DEFAULT 0,
                note          TEXT
            )
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_keys_bound ON keys(bound_uid)")
        conn.commit()
    finally:
        conn.close()


def _row(r):
    if r is None:
        return None
    d = dict(r)
    d["blocked"] = bool(d.get("blocked"))
    d["status"] = status_of(d)
    return d


def status_of(d):
    if d.get("blocked"):
        return "blocked"
    if d.get("bound_uid") and d.get("expires_at"):
        return "active" if d["expires_at"] > time.time() else "expired"
    if d.get("activated_at"):
        return "expired"
    return "unused"


def normalize_key(raw):
    if not raw:
        return ""
    keep = [c for c in str(raw).upper() if c.isalnum() or c == "-"]
    return "".join(keep).strip("-")


def _rand(n=4):
    return "".join(secrets.choice(ALPHABET) for _ in range(n))


def new_code(prefix="ASN"):
    return "%s-%s-%s-%s" % (prefix.upper(), _rand(), _rand(), _rand())


# ------------------------------------------------------------------- create
def create(count=1, hours=None, note="", prefix="ASN"):
    hours = float(hours or DEFAULT_HOURS)
    if hours <= 0:
        hours = DEFAULT_HOURS
    count = max(1, min(int(count or 1), 500))
    out = []
    conn = _connect()
    try:
        for _ in range(count):
            code = new_code(prefix)
            for _try in range(20):
                cur = conn.execute("SELECT 1 FROM keys WHERE key=?", (code,))
                if not cur.fetchone():
                    break
                code = new_code(prefix)
            conn.execute(
                "INSERT INTO keys(key,duration,created_at,note) VALUES(?,?,?,?)",
                (code, hours, time.time(), (note or "")[:200]))
            out.append(code)
        conn.commit()
    finally:
        conn.close()
    return out


def get(key):
    key = normalize_key(key)
    if not key:
        return None
    conn = _connect()
    try:
        return _row(conn.execute("SELECT * FROM keys WHERE key=?", (key,)).fetchone())
    finally:
        conn.close()


def session(uid):
    """Tra ve key con hieu luc cua user nay, hoac None."""
    if not uid:
        return None
    conn = _connect()
    try:
        r = conn.execute(
            "SELECT * FROM keys WHERE bound_uid=? AND blocked=0 AND expires_at>? "
            "ORDER BY expires_at DESC LIMIT 1", (int(uid), time.time())).fetchone()
        return _row(r)
    finally:
        conn.close()


def last_key_of(uid):
    """Key gan day nhat cua user (ke ca het han) - de hien thi loi phu hop."""
    conn = _connect()
    try:
        r = conn.execute("SELECT * FROM keys WHERE bound_uid=? ORDER BY "
                         "COALESCE(expires_at,0) DESC LIMIT 1", (int(uid),)).fetchone()
        return _row(r)
    finally:
        conn.close()


def activate(raw, uid, name=""):
    """Kich hoat key cho user. Tra ve (trang_thai, row|None).

    trang thai: ok | bad | blocked | other | expired
    """
    key = normalize_key(raw)
    row = get(key)
    if not row:
        return "bad", None
    if row["blocked"]:
        return "blocked", row
    uid = int(uid)
    if row["bound_uid"] and int(row["bound_uid"]) != uid:
        return "other", row
    now = time.time()
    if row["activated_at"]:
        if (row["expires_at"] or 0) <= now:
            return "expired", row
        # con han - nhap lai key cua chinh minh: chi tinh them 1 lan dung
        conn = _connect()
        try:
            conn.execute("UPDATE keys SET uses=uses+1 WHERE key=?", (key,))
            conn.commit()
        finally:
            conn.close()
        return "ok", get(key)

    expires = now + float(row["duration"] or DEFAULT_HOURS) * 3600
    conn = _connect()
    try:
        conn.execute(
            "UPDATE keys SET activated_at=?, expires_at=?, bound_uid=?, bound_name=?, "
            "uses=uses+1 WHERE key=?",
            (now, expires, uid, (name or "")[:80], key))
        conn.commit()
    finally:
        conn.close()
    return "ok", get(key)


# ------------------------------------------------------------------- admin
def extend(key, hours=None):
    hours = float(hours or DEFAULT_HOURS)
    if hours <= 0:
        hours = DEFAULT_HOURS
    row = get(key)
    if not row:
        return None
    conn = _connect()
    try:
        if not row["activated_at"]:
            conn.execute("UPDATE keys SET duration=duration+? WHERE key=?",
                         (hours, row["key"]))
        else:
            base = max(time.time(), row["expires_at"] or 0)
            conn.execute("UPDATE keys SET expires_at=?, blocked=0 WHERE key=?",
                         (base + hours * 3600, row["key"]))
        conn.commit()
    finally:
        conn.close()
    return get(key)


def reset(key):
    """Go binding + dua dong ho ve 0 de key dung lai duoc tu dau."""
    row = get(key)
    if not row:
        return None
    conn = _connect()
    try:
        conn.execute(
            "UPDATE keys SET activated_at=NULL, expires_at=NULL, bound_uid=NULL, "
            "bound_name=NULL, uses=0, blocked=0 WHERE key=?", (row["key"],))
        conn.commit()
    finally:
        conn.close()
    return get(key)


def set_blocked(key, blocked=True):
    row = get(key)
    if not row:
        return None
    conn = _connect()
    try:
        conn.execute("UPDATE keys SET blocked=? WHERE key=?",
                     (1 if blocked else 0, row["key"]))
        conn.commit()
    finally:
        conn.close()
    return get(key)


def regen(key, prefix="ASN"):
    """Doi ma key (giu nguyen han + binding)."""
    row = get(key)
    if not row:
        return None
    new = new_code(prefix)
    conn = _connect()
    try:
        for _ in range(20):
            if not conn.execute("SELECT 1 FROM keys WHERE key=?", (new,)).fetchone():
                break
            new = new_code(prefix)
        conn.execute("UPDATE keys SET key=? WHERE key=?", (new, row["key"]))
        conn.commit()
    finally:
        conn.close()
    return get(new)


def delete(key):
    row = get(key)
    if not row:
        return False
    conn = _connect()
    try:
        conn.execute("DELETE FROM keys WHERE key=?", (row["key"],))
        conn.commit()
    finally:
        conn.close()
    return True


def listing(q="", status="", limit=500):
    sql = "SELECT * FROM keys"
    args = []
    where = []
    if q:
        where.append("(key LIKE ? OR bound_name LIKE ? OR CAST(bound_uid AS TEXT) LIKE ?)")
        like = "%%%s%%" % q.strip()
        args += [like, like, like]
    if status == "unused":
        where.append("activated_at IS NULL")
    elif status == "active":
        where.append("activated_at IS NOT NULL AND blocked=0 AND expires_at>?")
        args.append(time.time())
    elif status == "expired":
        where.append("activated_at IS NOT NULL AND expires_at<=?")
        args.append(time.time())
    elif status == "blocked":
        where.append("blocked=1")
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY created_at DESC LIMIT %d" % max(1, min(int(limit), 2000))
    conn = _connect()
    try:
        return [_row(r) for r in conn.execute(sql, args).fetchall()]
    finally:
        conn.close()


def stats():
    now = time.time()
    conn = _connect()
    try:
        total = conn.execute("SELECT COUNT(*) c FROM keys").fetchone()["c"]
        active = conn.execute(
            "SELECT COUNT(*) c FROM keys WHERE bound_uid IS NOT NULL AND blocked=0 "
            "AND expires_at>?", (now,)).fetchone()["c"]
        unused = conn.execute(
            "SELECT COUNT(*) c FROM keys WHERE activated_at IS NULL").fetchone()["c"]
        expired = conn.execute(
            "SELECT COUNT(*) c FROM keys WHERE activated_at IS NOT NULL AND expires_at<=?",
            (now,)).fetchone()["c"]
        blocked = conn.execute(
            "SELECT COUNT(*) c FROM keys WHERE blocked=1").fetchone()["c"]
        users = conn.execute(
            "SELECT COUNT(DISTINCT bound_uid) c FROM keys WHERE bound_uid IS NOT NULL"
        ).fetchone()["c"]
    finally:
        conn.close()
    return {"total": total, "active": active, "unused": unused,
            "expired": expired, "blocked": blocked, "users": users}


# -------------------------------------------------------------- export/json
def export_rows():
    conn = _connect()
    try:
        return [dict(r) for r in conn.execute("SELECT * FROM keys").fetchall()]
    finally:
        conn.close()


def import_rows(rows):
    n = 0
    conn = _connect()
    try:
        for r in rows:
            code = normalize_key(r.get("key"))
            if not code:
                continue
            try:
                conn.execute(
                    "INSERT OR REPLACE INTO keys(key,duration,created_at,activated_at,"
                    "expires_at,bound_uid,bound_name,blocked,uses,note) "
                    "VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (code, float(r.get("duration") or DEFAULT_HOURS),
                     float(r.get("created_at") or time.time()),
                     r.get("activated_at"), r.get("expires_at"),
                     r.get("bound_uid"), r.get("bound_name"),
                     1 if r.get("blocked") else 0, int(r.get("uses") or 0),
                     r.get("note")))
                n += 1
            except (sqlite3.Error, TypeError, ValueError):
                continue
        conn.commit()
    finally:
        conn.close()
    return n


def dump_json():
    return json.dumps({"exported_at": time.time(), "keys": export_rows()},
                      ensure_ascii=False, indent=1)
