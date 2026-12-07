# -*- coding: utf-8 -*-
"""Mo phong hoi thoai Telegram (khong goi Telegram, khong gui tin that)."""
import os
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="asn-flow-")
os.environ["BOT_TOKEN"] = "0:test"
os.environ["ADMIN_PASSWORD"] = "p"
os.environ["ADMIN_IDS"] = "900"

import store
import bot

OUT = []
STARTED = []

bot.send = lambda chat_id, text, markdown=False: OUT.append(text) or {"message_id": 1}
bot.start_job = lambda chat_id, uid, phone, rounds, delay, only, mode='auto', hits=1: STARTED.append(
    (uid, phone, rounds, hits)) or type("J", (), {"id": 99, "rounds": rounds, "delay": delay,
                                                  "hits": hits})()


def say(uid, text, name="Tester"):
    OUT.clear()
    bot.handle({"chat": {"id": uid}, "from": {"id": uid, "first_name": name}, "text": text})
    return "\n".join(OUT)


FAIL = []


def check(name, cond, extra=""):
    print(("OK   " if cond else "FAIL ") + name + ("  " + str(extra)[:120] if extra else ""))
    if not cond:
        FAIL.append(name)


# chua co key
r = say(7001, "/start")
check("/start chua co key => hoi key", "CẦN KEY" in r, r[:60])

r = say(7001, "/spam 09877111111")
check("chua key => khong cho spam", "CẦN KEY" in r and not STARTED)

r = say(7001, "HELLO")
check("chuoi rac => nhac dung huong dan", "help" in r.lower() or "key" in r.lower())

r = say(7001, "ASN-AAAA-AAAA-AAAA")
check("key sai => bao sai", "không đúng" in r, r[:80])

codes = store.create(count=2, hours=24)
r = say(7001, codes[0], "Nguyen Van A")
check("nhap key dung => kich hoat", "KÍCH HOẠT THÀNH CÔNG" in r and "Còn lại" in r, r[:60])
check("binding dung uid", store.session(7001)["bound_uid"] == 7001)

r = say(7001, "/spam 09877111111 2")
check("co key => chay duoc", STARTED and str(STARTED[-1][1]).endswith("9877111111"), STARTED)

# nguoi khac dung key da binding
OUT.clear()
bot.handle({"chat": {"id": 7002}, "from": {"id": 7002, "first_name": "B"}, "text": codes[0]})
check("key cua nguoi khac => tu choi", "tài khoản khác" in "\n".join(OUT), "\n".join(OUT)[:80])

r = say(7002, "/spam 09877111111")
check("nguoi la chua co key => hoi key", "CẦN KEY" in r)

# het han 24h
conn = store._connect()
conn.execute("UPDATE keys SET expires_at=? WHERE key=?", (time.time() - 10, codes[0]))
conn.commit()
conn.close()
OUT.clear()
bot.handle({"chat": {"id": 7001}, "from": {"id": 7001, "first_name": "A"}, "text": "/spam 09877111111"})
check("het han => bat nhap key moi", "CẦN KEY" in "\n".join(OUT), "\n".join(OUT)[:80])

r = say(7001, "/key")
check("/key bao key cu het han", "hết hạn" in r, r[:80])

r = say(7001, codes[0])
check("nhap lai key cu => bao het han", "đã hết hạn" in r and "key mới" in r, r[:80])

r = say(7001, codes[1])
check("nhap key moi => vao duoc", "KÍCH HOẠT THÀNH CÔNG" in r, r[:60])

r = say(7001, "/help")
check("/help hien han key", "còn" in r and "Key" in r, r[:80])

# admin
r = say(900, "/genkey 2 24")
check("/genkey cho admin", "2 key" in r, r[:60])
r = say(7001, "/genkey 2 24")
check("/genkey chan nguoi thuong", "admin" in r.lower(), r[:60])

# /id van hoat dong khi chua co key
OUT.clear()
bot.handle({"chat": {"id": 7003}, "from": {"id": 7003}, "text": "/id"})
check("/id khong can key", "7003" in "\n".join(OUT), "\n".join(OUT)[:60])

print("\n=== %d FAIL ===" % len(FAIL))
if FAIL:
    print(FAIL)
    sys.exit(1)
print("TAT CA PASS")
