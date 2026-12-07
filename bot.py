# -*- coding: utf-8 -*-
"""
bot.py - Telegram bot dieu khien tool, chay duoc tren Render (Web Service).

Ai cung dung duoc - KHONG can xin Telegram ID. Nhung phai co KEY:
    - Lan dau nhan key vao chat (key do admin tao o /admin)
    - Key co han (mac dinh 24h tu luc kich hoat), het han phai nhap key MOI
    - 1 key = 1 tai khoan Telegram

Lenh:
    /start /help    -> huong dan (tu hoi key neu chua co)
    /key            -> xem key con lai bao lau / nhap key moi
    /spam <sdt> [so_vong] [delay] [danh_sach_api]
    /stop /status /stats /apis /id
    /genkey [sl] [gio]  -> chi admin (ADMIN_IDS) tao key nhanh

Bien moi truyen:
    BOT_TOKEN        (bat buoc)
    ADMIN_PASSWORD   mat khau vao web /admin  (bat buoc, khong dat se tu sinh + in ra log)
    ADMIN_IDS        (tuy chon) chi de dung /genkey, KHONG con khoa nguoi dung
    KEY_HOURS        han mac dinh cua key (24)
    DATA_DIR         thu muc luu keys.db (vd /var/data neu gan Render Disk)
    DEFAULT_ROUNDS / DEFAULT_DELAY / DEFAULT_HITS / MAX_WORKERS / API_TIMEOUT / WEBHOOK_KEY
"""
from __future__ import annotations

import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import requests

import admin
import apis
import countries
import health
import intl_apis
import keys
import router
import runner
import store

TOKEN = os.environ.get("BOT_TOKEN", "").strip()
ADMIN_IDS = {x.strip() for x in os.environ.get("ADMIN_IDS", "").split(",") if x.strip()}
DEFAULT_ROUNDS = int(os.environ.get("DEFAULT_ROUNDS", "1") or 1)
DEFAULT_DELAY = float(os.environ.get("DEFAULT_DELAY", "1") or 1)
MAX_WORKERS = int(os.environ.get("MAX_WORKERS", "80") or 80)
DEFAULT_HITS = int(os.environ.get("DEFAULT_HITS", "2") or 2)   # so tin moi API ban ra trong 1 vong
WEBHOOK_KEY = os.environ.get("WEBHOOK_KEY", "").strip()
API_BASE = "https://api.telegram.org/bot%s/" % TOKEN

PUBLIC_URL = os.environ.get("PUBLIC_URL", "").strip().rstrip("/")

JOBS = {}           # job_id -> Job
USER_JOB = {}       # uid -> Job
JOB_MSG = {}        # job_id -> (chat_id, message_id)
LOCK = threading.Lock()

store.init()


# ------------------------------------------------------------------ telegram
def tg(method, **params):
    for attempt in range(3):
        try:
            r = requests.post(API_BASE + method, json=params, timeout=40)
            data = r.json()
            if data.get("ok"):
                return data.get("result")
            err = data.get("description", "")
            if "retry after" in err.lower():
                time.sleep(3)
                continue
            return None
        except Exception:
            time.sleep(1 + attempt)
    return None


def send(chat_id, text, markdown=False):
    params = {"chat_id": chat_id, "text": text[:4000], "disable_web_page_preview": True}
    if markdown:
        params["parse_mode"] = "HTML"
    return tg("sendMessage", **params)


def edit(chat_id, message_id, text, markdown=True):
    params = {"chat_id": chat_id, "message_id": message_id, "text": text[:4000],
              "disable_web_page_preview": True}
    if markdown:
        params["parse_mode"] = "HTML"
    return tg("editMessageText", **params)


def is_admin(uid):
    return bool(ADMIN_IDS) and str(uid) in ADMIN_IDS


# --------------------------------------------------------------------- keys
def left_text(row):
    if not row:
        return "không có"
    ms = (row.get("expires_at") or 0) - time.time()
    if ms <= 0:
        return "đã hết hạn"
    h = int(ms // 3600)
    m = int((ms % 3600) // 60)
    return ("%dh %02dm" % (h, m)) if h else ("%dm" % max(1, m))


KEY_PROMPT = (
    "🔑 <b>CẦN KEY ĐỂ DÙNG BOT</b>\n\n"
    "Bot mở cho tất cả mọi người, nhưng lần đầu phải nhập key.\n"
    "→ Gửi key vào ô chat này (dạng <code>ASN-XXXX-XXXX-XXXX</code>), không cần gõ lệnh.\n\n"
    "<b>Cách hoạt động</b>\n"
    "• Key bắt đầu tính giờ từ lúc nhập lần đầu\n"
    "• Hết hạn sau 24 giờ → phải nhập <b>key mới</b>\n"
    "• 1 key dùng cho 1 tài khoản Telegram\n\n"
    "Chưa có key? Liên hệ admin để lấy."
)


def prompt_key(chat_id, extra=""):
    text = KEY_PROMPT
    if extra:
        text = extra + "\n\n" + text
    send(chat_id, text, True)


def try_activate(chat_id, uid, name, raw):
    state, row = store.activate(raw, uid, name)
    if state == "ok":
        send(chat_id,
             "✅ <b>KÍCH HOẠT THÀNH CÔNG</b>\n\n"
             "🔑 Key: <code>%s</code>\n"
             "⏳ Còn lại: <b>%s</b>\n"
             "📅 Hết hạn: %s (giờ VN)\n\n"
             "Gõ /spam 09877111111 để chạy. Gõ /help xem hướng dẫn."
             % (row["key"], left_text(row), vn_time(row.get("expires_at"))), True)
        return True
    if state == "expired":
        send(chat_id,
             "⌛ Key <code>%s</code> đã hết hạn.\n"
             "Key chỉ sống 24 giờ — bạn cần nhập <b>key mới</b>." % row["key"], True)
    elif state == "other":
        send(chat_id,
             "🚫 Key <code>%s</code> đã được dùng cho tài khoản khác.\n"
             "Mỗi key chỉ dùng cho 1 Telegram. Nhập key khác hoặc liên hệ admin." % row["key"], True)
    elif state == "blocked":
        send(chat_id, "🚫 Key <code>%s</code> đã bị chặn. Liên hệ admin." % row["key"], True)
    else:
        send(chat_id, "❌ Key không đúng. Kiểm tra lại hoặc liên hệ admin.", True)
    return False


def vn_time(ts):
    if not ts:
        return "—"
    return time.strftime("%d/%m/%Y %H:%M", time.localtime(ts + 7 * 3600))


# ---------------------------------------------------------------------- jobs
def progress_text(job):
    head = "⏹ ĐÃ DỪNG" if job.cancelled else ("🏁 XONG" if job.finished_at else "🚀 ĐANG CHẠY")
    c = job.counts
    flag = countries.FLAG.get(getattr(job, "country", ""), "🌐")
    cname = countries.NAME_VI.get(getattr(job, "country", ""), getattr(job, "country", "?"))
    alive = max(0, len(job.targets()) - len(getattr(job, "dead", ())))
    dead = len(getattr(job, "dead", ()))
    done = c.get("ok", 0) + c.get("fail", 0) + c.get("err", 0) + c.get("sent", 0)
    return (
        "%s  <b>Job #%s</b>\n"
        "📱 Số: <code>%s</code>  %s %s\n"
        "🔁 Vòng: %s/%s   💥 %s tin/API/vòng   ⏱ %.1fs\n"
        "✅ OK: %s   ❌ FAIL: %s   ⚠️ ERR: %s   ➖ Không rõ: %s\n"
        "🔧 API: %s chạy%s   📨 Đã bắn: %s"
    ) % (head, job.id, job.phone, flag, cname, job.ended, job.rounds,
         getattr(job, "hits", 1), job.elapsed,
         c.get("ok", 0), c.get("fail", 0), c.get("err", 0), c.get("sent", 0),
         alive, (" (bỏ %s API chết)" % dead) if dead else "", done)


def start_job(chat_id, uid, phone, rounds, delay, only, mode="auto", hits=1):
    job = runner.Job(phone=phone, rounds=rounds, delay=delay, hits=hits,
                     workers=MAX_WORKERS, only=only, owner=uid, mode=mode)
    with LOCK:
        JOBS[job.id] = job
        USER_JOB[uid] = job
    msg = send(chat_id, progress_text(job), True)
    if msg:
        JOB_MSG[job.id] = (chat_id, msg["message_id"])

    def on_round(j):
        loc = JOB_MSG.get(j.id)
        if not loc:
            return
        try:
            edit(loc[0], loc[1], progress_text(j))
        except Exception:
            pass

    def work():
        try:
            runner.run_job(job, on_round=on_round)
        except Exception as exc:  # noqa: BLE001
            job.error = str(exc)[:300]
        loc = JOB_MSG.get(job.id)
        final = progress_text(job) + "\n\n" + (job.error or "Hoàn tất.")
        if loc:
            try:
                edit(loc[0], loc[1], final[:3900])
            except Exception:
                send(loc[0], final[:3900])
        else:
            send(chat_id, final[:3900])
        with LOCK:
            if USER_JOB.get(uid) is job:
                USER_JOB.pop(uid, None)

    threading.Thread(target=work, daemon=True).start()
    return job


# ------------------------------------------------------------------ commands
HELP = """<b>ASN SMS BOT</b>
%(key_line)s

<b>Gửi tin</b>
/spam <code>09877111111</code> — chạy TẤT CẢ API còn sống, 1 vòng
/spam <code>09877111111 3</code> — 3 vòng
/spam <code>09877111111 3 1 all 3</code> — 3 vòng, mỗi API bắn 3 tin/vòng
/spam <code>09877111111 5 0.5 all 5</code> — 5 vòng × 5 tin/API = dồn dập
/spam <code>09877111111 2 1 twilio,smsru</code> — chỉ định API
/spam <code>+8613800138000 2</code> — số Trung Quốc

<b>Cú pháp đầy đủ</b>
<code>/spam &lt;sđt&gt; [vòng] [nghỉ_giây] [api|mode] [tin_mỗi_API_mỗi_vòng]</code>
• vòng: 1–500 (mặc định %(rounds)s)
• tin/API/vòng: 1–100 (mặc định %(hits)s) → tổng tin = API × vòng × tin
• mode: <code>all</code> (mặc định) · <code>vn-free</code> (chỉ API VN, free) · <code>intl</code> (chỉ gateway có key)
• API chết 3 lần liên tiếp → tự loại, dồn lực sang API sống

<b>Kiểm tra</b>
/scan — dò API nào còn sống (không gửi tin, chỉ kiểm tra)
/providers — gateway quốc tế nào đã có key
/apis [vn|cn|us|ru|th|br|all] — xem danh sách
/stats — bảng điểm API sống tốt nhất

<b>Khác</b>
/stop — dừng job
/status — xem tiến độ
/key — hạn key / nhập key mới
/id /help

Tổng: %(total)s API (%(intl)s gateway quốc tế + %(vn)s API VN).
%(cfg)s
"""


def help_text(uid):
    row = store.session(uid)
    if row:
        line = "🔑 Key: <code>%s</code> · còn <b>%s</b>" % (row["key"], left_text(row))
    else:
        line = "🔑 Chưa có key — gõ /key để nhập."
    cfg_names = intl_apis.configured_names()
    cfg = ("🌍 Gateway có key: %s" % ", ".join(cfg_names)) if cfg_names else \
          "⚠️ Chưa cấu hình gateway quốc tế nào — số nước ngoài sẽ không gửi được.\nXem /providers"
    return HELP % {"key_line": line, "total": apis.total() + intl_apis.total(),
                   "intl": intl_apis.total(), "vn": apis.total(), "cfg": cfg,
                   "rounds": DEFAULT_ROUNDS, "hits": DEFAULT_HITS}


def handle(msg):
    chat = msg.get("chat", {})
    chat_id = chat.get("id")
    frm = msg.get("from", {}) or {}
    uid = frm.get("id")
    name = " ".join(x for x in [frm.get("first_name"), frm.get("last_name")] if x)
    if not name:
        name = frm.get("username") or ""
    text = (msg.get("text") or "").strip()
    if not text:
        return

    # ---- khong phai lenh => thu hieu la key
    if not text.startswith("/"):
        if store.session(uid):
            send(chat_id, "Bạn đã có key còn hạn (%s).\nMuốn đổi key thì gõ /key rồi gửi key mới."
                 % left_text(store.session(uid)))
            return
        if len(key_text(text)) < 8:
            send(chat_id, "Gõ /help để xem hướng dẫn, hoặc /key để nhập key.")
            return
        try_activate(chat_id, uid, name, text)
        return

    parts = text.split()
    cmd = parts[0].split("@")[0].lower()

    if cmd == "/id":
        send(chat_id, "Telegram ID của bạn: <code>%s</code>\nChat ID: <code>%s</code>"
             % (uid, chat_id), True)
        return

    if cmd in ("/start", "/help"):
        if not store.session(uid):
            send(chat_id, "👋 <b>Chào %s!</b>\n\nBot dùng được cho tất cả mọi người, "
                          "chỉ cần 1 key là chạy." % (name or "bạn"), True)
            prompt_key(chat_id)
        else:
            send(chat_id, help_text(uid), True)
        return

    if cmd == "/key":
        row = store.session(uid)
        if row:
            send(chat_id,
                 "🔑 Key hiện tại: <code>%s</code>\n⏳ Còn lại: <b>%s</b>\n"
                 "📅 Hết hạn: %s (giờ VN)\n\nMuốn đổi sang key khác? Gửi key mới vào chat."
                 % (row["key"], left_text(row), vn_time(row.get("expires_at"))), True)
        else:
            old = store.last_key_of(uid)
            extra = ""
            if old and old["status"] == "expired":
                extra = "⌛ Key cũ (<code>%s</code>) đã hết hạn sau 24h." % old["key"]
            prompt_key(chat_id, extra)
        return

    # ---- admin: tao key nhanh trong chat
    if cmd == "/genkey":
        if not is_admin(uid):
            send(chat_id, "Lệnh này chỉ dành cho admin.")
            return
        count = 1
        hours = store.DEFAULT_HOURS
        if len(parts) >= 2:
            try:
                count = max(1, min(int(parts[1]), 100))
            except ValueError:
                count = 1
        if len(parts) >= 3:
            try:
                hours = float(parts[2])
            except ValueError:
                hours = store.DEFAULT_HOURS
        codes = store.create(count=count, hours=hours, note="via /genkey")
        send(chat_id, "🔑 <b>%s key · hạn %sh</b>\n<code>%s</code>"
             % (len(codes), int(hours), "\n".join(codes)), True)
        return

    # ---- moi lenh con lai deu can key hop le
    row = store.session(uid)
    if not row:
        prompt_key(chat_id)
        return

    if cmd == "/apis":
        arg = parts[1].lower() if len(parts) > 1 else "all"
        lines = ["<b>Danh sách API</b>"]
        if arg in ("all", "intl"):
            lines.append("\n<b>🌍 Gateway quốc tế (%s)</b>" % intl_apis.total())
            for p in intl_apis.PROVIDERS:
                cc = "🌐" if "*" in p.countries else "".join(
                    countries.FLAG.get(x, x) for x in p.countries)
                mark = "✅" if p.configured() else "⚪"
                lines.append("%s <code>%-12s</code> %s %s" % (mark, p.name, cc, p.title))
        if arg in ("all", "vn"):
            names = apis.NAMES
            blocks = [", ".join(names[i:i + 5]) for i in range(0, len(names), 5)]
            lines.append("\n<b>🇻🇳 API nội địa VN (%s)</b>\n<code>%s</code>"
                         % (len(names), "\n".join(blocks)))
        elif arg in countries.FLAG or arg.upper() in countries.NAME_VI:
            iso = arg.upper()
            hits = intl_apis.by_country(iso)
            lines.append("\n%s <b>%s</b>" % (countries.FLAG.get(iso, ""),
                                             countries.NAME_VI.get(iso, iso)))
            for p in hits or []:
                lines.append("%s <code>%s</code> %s" % ("✅" if p.configured() else "⚪", p.name, p.title))
            if not hits:
                lines.append("Không có gateway riêng cho nước này — dùng gateway 🌐 (Twilio/Vonage…).")
        send(chat_id, "\n".join(lines)[:3900], True)
        return

    if cmd == "/providers":
        lines = ["<b>Gateway quốc tế</b>",
                 "✅ = đã có key · ⚪ = chưa cấu hình (bị bỏ qua)\n"]
        for p in intl_apis.PROVIDERS:
            if p.configured():
                continue
            miss = keys.missing(p.name)
            lines.append("⚪ <code>%-12s</code> thiếu: %s" % (p.name, ", ".join(miss[:3])))
        ok = [p for p in intl_apis.PROVIDERS if p.configured()]
        if ok:
            lines.insert(1, "Đang dùng được: <b>%s</b>" % ", ".join(p.name for p in ok))
        else:
            lines.insert(1, "⚠️ Chưa có gateway nào được cấu hình.")
        lines.append("\nThêm key vào biến môi trường hoặc keys.json rồi khởi động lại.")
        send(chat_id, "\n".join(lines)[:3900], True)
        return

    if cmd == "/scan":
        send(chat_id, "🔎 Đang dò API còn sống (không gửi tin nhắn)...")

        def _scan():
            try:
                intl_res = health.probe_intl()
                b = health.probe_builtin()
                lines = ["<b>Kết quả dò</b>"]
                if intl_res:
                    lines.append("\n<b>🌍 Gateway</b>")
                    for name, ok, msg in intl_res:
                        mark = "✅" if ok else ("❔" if ok is None else "❌")
                        lines.append("%s <code>%s</code> %s" % (mark, name, msg[:60]))
                lines.append("\n<b>🇻🇳 API VN</b>")
                lines.append("Domain sống: <b>%s</b> / %s · chết: <b>%s</b>"
                             % (b["up"], b["hosts"], b["down"]))
                lines.append("API sẽ bị loại khỏi danh sách: %s" % b["down"])
                send(chat_id, "\n".join(lines)[:3900], True)
            except Exception as exc:  # noqa: BLE001
                send(chat_id, "Dò lỗi: %s" % str(exc)[:120])

        threading.Thread(target=_scan, daemon=True).start()
        return

    if cmd == "/stats":
        data = health._load()
        rows = []
        for p in intl_apis.PROVIDERS:
            e = data.get(p.name, {})
            if e.get("ok") or e.get("fail") or e.get("err"):
                rows.append((p.name, health.score(p.name, data), e.get("ok", 0),
                             e.get("fail", 0), e.get("err", 0)))
        for name, _fn in apis.REGISTRY:
            e = data.get(name, {})
            if e.get("ok") or e.get("fail") or e.get("err"):
                rows.append((name, health.score(name, data), e.get("ok", 0),
                             e.get("fail", 0), e.get("err", 0)))
        if not rows:
            send(chat_id, "Chưa có dữ liệu, chạy /spam hoặc /scan trước đã.")
            return
        rows.sort(key=lambda r: (-r[1], -r[2]))
        lines = ["<b>API sống tốt nhất</b>"]
        for name, sc, ok_, fail_, err_ in rows[:15]:
            lines.append("<code>%-14s</code> điểm %-6.0f OK %-3s FAIL %-3s ERR %-3s"
                         % (name, sc, ok_, fail_, err_))
        send(chat_id, "\n".join(lines), True)
        return

    if cmd == "/stop":
        job = USER_JOB.get(uid)
        if not job:
            send(chat_id, "Không có job nào đang chạy.")
            return
        job.cancel()
        send(chat_id, "⏹ Đã gửi lệnh dừng job #%s, đang kết thúc request còn lại..." % job.id)
        return

    if cmd == "/status":
        job = USER_JOB.get(uid)
        if not job:
            send(chat_id, "Không có job nào đang chạy.")
            return
        send(chat_id, progress_text(job).replace("<b>", "").replace("</b>", "")
             .replace("<code>", "").replace("</code>", ""))
        return

    if cmd == "/spam":
        if len(parts) < 2:
            send(chat_id, "Thiếu số điện thoại.\n"
                          "Ví dụ: <code>/spam 09877111111 3</code>\n"
                          "Số nước ngoài: <code>/spam +8613800138000 2</code>", True)
            return
        num = runner.normalize_phone(parts[1])
        if not num:
            send(chat_id, "Số không hợp lệ: <code>%s</code>\n"
                          "Dùng dạng 0xxxxxxxxx (VN) hoặc +&lt;mã nước&gt;xxxxxxxx (quốc tế)."
                 % parts[1][:20], True)
            return
        old = USER_JOB.get(uid)
        if old and old.running:
            send(chat_id, "Đang có job #%s chạy. Gửi /stop trước." % old.id)
            return
        rounds = DEFAULT_ROUNDS
        delay = DEFAULT_DELAY
        hits = DEFAULT_HITS
        only = None
        mode = "auto"
        if len(parts) >= 3:
            try:
                rounds = int(parts[2])
            except ValueError:
                send(chat_id, "Số vòng phải là số nguyên.")
                return
            rounds = max(1, min(rounds, 500))
        if len(parts) >= 4:
            try:
                delay = float(parts[3])
            except ValueError:
                send(chat_id, "Delay phải là số (giây).")
                return
        if len(parts) >= 5:
            arg = parts[4].strip().lower()
            if arg in router.MODES:
                mode = arg
            elif arg == "intl":
                mode = "intl"
            else:
                only = [x.strip() for x in arg.split(",") if x.strip()]
                missing = [x for x in only if not apis.get(x) and not intl_apis.get(x)]
                if missing:
                    send(chat_id, "API không tồn tại: %s\nXem /apis" % ", ".join(missing[:10]))
                    return
        if len(parts) >= 6:
            try:
                hits = int(parts[5])
            except ValueError:
                send(chat_id, "Số tin mỗi API mỗi vòng phải là số nguyên (1-100).")
                return
            hits = max(1, min(hits, 100))

        info = router.explain(num, only=only, mode=mode)
        if info["total"] == 0:
            if num.country != "VN" and not info["intl_configured"]:
                send(chat_id,
                     "⚠️ Chưa có gateway nào gửi được sang <b>%s</b>.\n\n"
                     "Cần cấu hình ít nhất 1 trong: %s\n"
                     "Xem /providers để biết thiếu field nào."
                     % (countries.label(num.country), ", ".join(info["intl_available"][:8])), True)
            else:
                send(chat_id, "Không còn API nào sống cho số này. Chạy /scan để dò lại.")
            return

        job = start_job(chat_id, uid, num, rounds, delay, only, mode, hits=hits)
        send(chat_id,
             "▶️ <b>Job #%s</b> · %s %s\n"
             "📞 <code>%s</code> · %s vòng · nghỉ %.1fs\n"
             "💥 %s tin/API/vòng → tổng khoảng <b>%s tin</b>\n"
             "🔧 %s API sẽ chạy%s"
             % (job.id, countries.FLAG.get(num.country, "🌐"),
                countries.NAME_VI.get(num.country, num.country), num.e164,
                job.rounds, job.delay, job.hits, info["total"] * job.rounds * job.hits,
                info["total"],
                (" (" + ", ".join(info["intl_configured"][:6]) + ")") if info["intl_configured"] else ""),
             True)
        return

    send(chat_id, "Lệnh lạ. Gửi /help")


def key_text(text):
    """Loc ve dung ky tu cua key: chu + so + dau '-', viet hoa."""
    return "".join(c for c in (text or "").upper() if c.isalnum() or c == "-")


def poll_loop():
    offset = 0
    while True:
        try:
            r = requests.get(API_BASE + "getUpdates",
                             params={"offset": offset, "timeout": 25,
                                     "allowed_updates": json.dumps(["message"])},
                             timeout=40)
            data = r.json()
            for upd in data.get("result", []):
                offset = upd["update_id"] + 1
                msg = upd.get("message")
                if msg:
                    try:
                        handle(msg)
                    except Exception as exc:  # noqa: BLE001
                        print("[handler]", exc)
        except Exception as exc:  # noqa: BLE001
            print("[poll]", exc)
            time.sleep(3)


# --------------------------------------------------------------- health/http
class Health(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _ok(self, body):
        raw = body.encode()
        self.send_response(200)
        self.send_header("content-type", "text/plain; charset=utf-8")
        self.send_header("content-length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if admin.handle(self):
            return
        if u.path in ("/health", "/ping"):
            return self._ok("ok  builtin=%s  intl=%s  intl_configured=%s  jobs=%s" % (
                apis.total(), intl_apis.total(), len(intl_apis.configured_names()), len(JOBS)))
        if u.path == "/run":
            if WEBHOOK_KEY and q.get("key", [""])[0] != WEBHOOK_KEY:
                return self._ok("bad key")
            phone = runner.normalize_phone(q.get("phone", [""])[0])
            if not phone:
                return self._ok("bad phone")
            rounds = int(q.get("rounds", [DEFAULT_ROUNDS])[0] or DEFAULT_ROUNDS)
            delay = float(q.get("delay", [DEFAULT_DELAY])[0] or DEFAULT_DELAY)
            hits = int(q.get("hits", [DEFAULT_HITS])[0] or DEFAULT_HITS)
            job = runner.Job(phone=phone, rounds=rounds, delay=delay, hits=hits, workers=MAX_WORKERS)
            threading.Thread(target=runner.run_job, args=(job,), daemon=True).start()
            return self._ok("started job #%s for %s" % (job.id, phone))
        self.send_response(404)
        self.send_header("content-length", "0")
        self.end_headers()

    def do_POST(self):
        # doc het body ngay, tranh ket noi keep-alive bi lech request sau
        try:
            length = int(self.headers.get("content-length") or 0)
        except ValueError:
            length = 0
        self._raw_body = self.rfile.read(length) if 0 < length <= 2_000_000 else b""
        if admin.handle(self):
            return
        self.send_response(404)
        self.send_header("content-length", "0")
        self.end_headers()


def main():
    if not TOKEN:
        print("!! Thieu BOT_TOKEN")
        sys.exit(1)
    note = admin.password_hint()
    if note:
        print(note)
    print("builtin apis =", apis.total(), "| intl gateways =", intl_apis.total(),
          "| configured =", intl_apis.configured_names() or "chua co",
          "| key db =", store.DB_PATH, "| admins =", ADMIN_IDS or "khong co")
    print("web admin: /admin  (mat khau: %s)"
          % ("ADMIN_PASSWORD" if not admin.GENERATED else "xem dong tren"))
    port = int(os.environ.get("PORT", "8080"))
    srv = ThreadingHTTPServer(("0.0.0.0", port), Health)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    print("server on :%s" % port)
    poll_loop()


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--cli":
        # che do thu tay: python3 bot.py --cli 09877111111 2 1
        phone = runner.normalize_phone(sys.argv[2]) if len(sys.argv) > 2 else None
        if not phone:
            print("dung: python3 bot.py --cli 0xxxxxxxxx [vong] [delay]")
            sys.exit(1)
        rounds = int(sys.argv[3]) if len(sys.argv) > 3 else 1
        delay = float(sys.argv[4]) if len(sys.argv) > 4 else 1.0
        hits = int(sys.argv[5]) if len(sys.argv) > 5 else DEFAULT_HITS
        j = runner.Job(phone=phone, rounds=rounds, delay=delay, hits=hits)
        runner.run_job(j, on_round=lambda job: print("\n" + progress_text(job)))
        print("\n" + progress_text(job))
    else:
        main()
