# -*- coding: utf-8 -*-
"""
admin.py - web admin de tao / gia han / reset key, chay chung port voi bot.

Route:
    GET  /                 -> trang quan tri (dang nhap bang ADMIN_PASSWORD)
    POST /api/login        -> {"password": "..."}  (set cookie)
    POST /api/logout
    GET  /api/stats
    GET  /api/keys?q=&status=
    POST /api/create       -> {"count": n, "hours": h, "note": "...", "prefix": "ASN"}
    POST /api/action       -> {"key": "...", "action": "extend|reset|block|unblock|regen|delete", "hours": 24}
    GET  /api/export       -> file JSON backup
    POST /api/import       -> {"keys": [...]}
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import time
from urllib.parse import parse_qs, urlparse

import store

COOKIE = "asn_admin"
SESSION_TTL = 12 * 3600
PASSWORD = os.environ.get("ADMIN_PASSWORD", "").strip()
GENERATED = False
if not PASSWORD:
    PASSWORD = secrets.token_urlsafe(9)
    GENERATED = True
SECRET = os.environ.get("ADMIN_SECRET", "").strip() or hashlib.sha256(
    ("asn-admin::" + PASSWORD).encode()).hexdigest()

_FAILS = {}          # ip -> [count, first_ts]


def password_hint():
    if GENERATED:
        return ("!! Chua dat ADMIN_PASSWORD - mat khau tam thoi: %s\n"
                "   Dat bien moi truong ADMIN_PASSWORD tren Render de co mat khau co dinh."
                % PASSWORD)
    return None


# --------------------------------------------------------------------- auth
def _sign(exp):
    raw = ("%d" % exp).encode()
    mac = hmac.new(SECRET.encode(), raw, hashlib.sha256).hexdigest()
    return "%d.%s" % (exp, mac)


def _check_token(tok):
    try:
        exp_s, mac = tok.split(".", 1)
        exp = int(exp_s)
    except (ValueError, AttributeError):
        return False
    if exp < time.time():
        return False
    good = hmac.new(SECRET.encode(), ("%d" % exp).encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(good, mac)


def _cookie(h, name):
    raw = h.headers.get("Cookie") or ""
    for part in raw.split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            if k.strip() == name:
                return v.strip()
    return ""


def _authed(h):
    return _check_token(_cookie(h, COOKIE))


def _client_ip(h):
    return (h.headers.get("X-Forwarded-For") or h.client_address[0] or "?").split(",")[0].strip()


def _rate_ok(ip):
    now = time.time()
    slot = _FAILS.setdefault(ip, [0, now])
    if now - slot[1] > 600:
        slot[0], slot[1] = 0, now
    return slot[0] < 12


# ------------------------------------------------------------------ response
def _send(h, code, body, ctype="application/json; charset=utf-8", extra=None):
    raw = body.encode() if isinstance(body, str) else body
    h.send_response(code)
    h.send_header("content-type", ctype)
    h.send_header("content-length", str(len(raw)))
    h.send_header("cache-control", "no-store")
    for k, v in (extra or []):
        h.send_header(k, v)
    h.end_headers()
    try:
        h.wfile.write(raw)
    except (BrokenPipeError, ConnectionResetError):
        pass


def _json(h, obj, code=200, extra=None):
    _send(h, code, json.dumps(obj, ensure_ascii=False), extra=extra)


def _read_json(h):
    cached = getattr(h, "_raw_body", None)
    if cached is not None:
        try:
            return json.loads(cached.decode("utf-8", "replace") or "{}")
        except ValueError:
            return {}
    try:
        length = int(h.headers.get("content-length") or 0)
    except ValueError:
        length = 0
    if length <= 0 or length > 2_000_000:
        return {}
    try:
        return json.loads(h.rfile.read(length).decode("utf-8", "replace") or "{}")
    except ValueError:
        return {}


# ------------------------------------------------------------------- routes
def handle(h):
    u = urlparse(h.path)
    path = u.path or "/"
    if path != "/" and path.endswith("/"):
        path = path.rstrip("/")
    q = parse_qs(u.query)
    method = h.command.upper()

    if path in ("/", "/admin"):
        _send(h, 200, PAGE, "text/html; charset=utf-8")
        return True

    if path == "/api/login" and method == "POST":
        ip = _client_ip(h)
        if not _rate_ok(ip):
            _json(h, {"ok": False, "error": "Qua nhieu lan sai, thu lai sau 10 phut."}, 429)
            return True
        body = _read_json(h)
        pw = str(body.get("password") or "")
        if hmac.compare_digest(pw, PASSWORD):
            _FAILS.pop(ip, None)
            tok = _sign(int(time.time()) + SESSION_TTL)
            _json(h, {"ok": True}, extra=[(
                "set-cookie",
                "%s=%s; Path=/; HttpOnly; SameSite=Lax; Max-Age=%d" % (COOKIE, tok, SESSION_TTL))])
        else:
            slot = _FAILS.setdefault(ip, [0, time.time()])
            slot[0] += 1
            _json(h, {"ok": False, "error": "Sai mat khau."}, 401)
        return True

    if path == "/api/logout" and method == "POST":
        _json(h, {"ok": True}, extra=[("set-cookie", "%s=; Path=/; Max-Age=0" % COOKIE)])
        return True

    if path.startswith("/api/"):
        if not _authed(h):
            _json(h, {"ok": False, "error": "Chua dang nhap."}, 401)
            return True

    if path == "/api/stats":
        _json(h, {"ok": True, "stats": store.stats()})
        return True

    if path == "/api/keys":
        rows = store.listing(q.get("q", [""])[0], q.get("status", [""])[0])
        _json(h, {"ok": True, "keys": rows, "stats": store.stats()})
        return True

    if path == "/api/create" and method == "POST":
        body = _read_json(h)
        try:
            count = int(body.get("count") or 1)
        except (TypeError, ValueError):
            count = 1
        try:
            hours = float(body.get("hours") or store.DEFAULT_HOURS)
        except (TypeError, ValueError):
            hours = store.DEFAULT_HOURS
        prefix = "".join(c for c in str(body.get("prefix") or "ASN").upper()
                         if c.isalnum())[:8] or "ASN"
        codes = store.create(count=count, hours=hours,
                             note=str(body.get("note") or "")[:200], prefix=prefix)
        _json(h, {"ok": True, "keys": codes, "stats": store.stats()})
        return True

    if path == "/api/action" and method == "POST":
        body = _read_json(h)
        key = body.get("key")
        action = str(body.get("action") or "")
        try:
            hours = float(body.get("hours") or store.DEFAULT_HOURS)
        except (TypeError, ValueError):
            hours = store.DEFAULT_HOURS
        if not key:
            _json(h, {"ok": False, "error": "Thieu key."}, 400)
            return True
        if action == "extend":
            row = store.extend(key, hours)
        elif action == "reset":
            row = store.reset(key)
        elif action == "block":
            row = store.set_blocked(key, True)
        elif action == "unblock":
            row = store.set_blocked(key, False)
        elif action == "regen":
            row = store.regen(key)
        elif action == "delete":
            ok = store.delete(key)
            _json(h, {"ok": ok, "error": None if ok else "Khong tim thay key.",
                      "stats": store.stats()})
            return True
        else:
            _json(h, {"ok": False, "error": "Action la."}, 400)
            return True
        if not row:
            _json(h, {"ok": False, "error": "Khong tim thay key."}, 404)
            return True
        _json(h, {"ok": True, "key": row, "stats": store.stats()})
        return True

    if path == "/api/export":
        stamp = time.strftime("%Y%m%d-%H%M%S")
        _send(h, 200, store.dump_json(),
              "application/json; charset=utf-8",
              extra=[("content-disposition",
                      'attachment; filename="asn-keys-%s.json"' % stamp)])
        return True

    if path == "/api/import" and method == "POST":
        body = _read_json(h)
        rows = body.get("keys")
        if not isinstance(rows, list):
            _json(h, {"ok": False, "error": "Du lieu sai."}, 400)
            return True
        n = store.import_rows(rows)
        _json(h, {"ok": True, "imported": n, "stats": store.stats()})
        return True

    return False


# --------------------------------------------------------------------- page
PAGE = r"""<!doctype html>
<html lang="vi">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>ASN KEY ADMIN</title>
<style>
:root{
  --red:#ff2d3f; --red2:#ff5a68; --ink:#0b0b0e;
  --glass:rgba(255,255,255,.045); --line:rgba(255,45,63,.22);
  --txt:#f3eef0; --dim:#9b9296;
}
*{box-sizing:border-box}
html,body{margin:0;padding:0}
body{
  min-height:100vh; color:var(--txt); font-family:"Inter",-apple-system,"Segoe UI",system-ui,sans-serif;
  background:
    radial-gradient(900px 520px at 12% -8%, rgba(255,45,63,.30), transparent 60%),
    radial-gradient(760px 520px at 96% 4%, rgba(120,10,26,.34), transparent 62%),
    radial-gradient(700px 600px at 50% 110%, rgba(255,45,63,.12), transparent 60%),
    #07070a;
  background-attachment:fixed;
}
body:before{
  content:""; position:fixed; inset:0; pointer-events:none; opacity:.35;
  background-image:linear-gradient(rgba(255,255,255,.024) 1px,transparent 1px),
                   linear-gradient(90deg,rgba(255,255,255,.024) 1px,transparent 1px);
  background-size:44px 44px;
}
.wrap{max-width:1180px; margin:0 auto; padding:26px 18px 60px; position:relative}
.glass{
  background:var(--glass); border:1px solid var(--line); border-radius:18px;
  backdrop-filter:blur(16px) saturate(140%); -webkit-backdrop-filter:blur(16px) saturate(140%);
  box-shadow:0 26px 60px rgba(0,0,0,.55), inset 0 1px 0 rgba(255,255,255,.07);
}
.brand{display:flex; align-items:center; gap:14px; margin-bottom:20px}
.logo{
  width:46px;height:46px;border-radius:14px;display:grid;place-items:center;font-weight:800;
  background:linear-gradient(145deg,#ff2d3f,#8d0d1c); color:#fff; letter-spacing:.5px;
  box-shadow:0 0 30px rgba(255,45,63,.55), inset 0 1px 0 rgba(255,255,255,.35);
}
.brand h1{font-size:19px;margin:0;letter-spacing:.6px}
.brand p{margin:3px 0 0;font-size:12px;color:var(--dim);letter-spacing:.4px}
.spacer{flex:1}
button{font-family:inherit;cursor:pointer;border:none;border-radius:12px;transition:.16s}
.btn{
  padding:11px 16px;font-size:13px;font-weight:650;letter-spacing:.2px;
  background:linear-gradient(145deg,var(--red),#a80f1e); color:#fff;
  box-shadow:0 10px 26px rgba(255,45,63,.30), inset 0 1px 0 rgba(255,255,255,.28);
}
.btn:hover{transform:translateY(-1px); filter:brightness(1.07)}
.btn:active{transform:translateY(0)}
.btn.ghost{background:rgba(255,255,255,.05); color:var(--txt); border:1px solid rgba(255,255,255,.12); box-shadow:none}
.btn.ghost:hover{border-color:rgba(255,45,63,.5); color:#fff}
.btn.tiny{padding:6px 10px;font-size:11.5px;border-radius:9px;font-weight:600}
.btn.danger{background:linear-gradient(145deg,#7a0b16,#3d060c); color:#ffb3ba; border:1px solid rgba(255,45,63,.35)}
input,select{
  width:100%; padding:11px 13px; border-radius:12px; font-size:13.5px; font-family:inherit;
  background:rgba(0,0,0,.42); border:1px solid rgba(255,255,255,.10); color:var(--txt); outline:none;
}
input:focus,select:focus{border-color:rgba(255,45,63,.62); box-shadow:0 0 0 3px rgba(255,45,63,.13)}
label{display:block;font-size:11.5px;color:var(--dim);margin:0 0 6px;letter-spacing:.5px;text-transform:uppercase}
.grid{display:grid;gap:14px}
.login{max-width:390px;margin:12vh auto 0;padding:28px}
.login h2{margin:0 0 6px;font-size:18px}
.login p{margin:0 0 20px;font-size:12.5px;color:var(--dim);line-height:1.6}
.chips{display:flex;gap:10px;flex-wrap:wrap;margin-bottom:18px}
.chip{
  padding:12px 16px;border-radius:14px;min-width:104px;
  background:rgba(255,255,255,.04); border:1px solid rgba(255,255,255,.08);
}
.chip b{display:block;font-size:21px;letter-spacing:.5px}
.chip span{font-size:11px;color:var(--dim);letter-spacing:.6px;text-transform:uppercase}
.chip.hot b{color:var(--red2)}
.panel{padding:20px;margin-bottom:16px}
.panel h3{margin:0 0 14px;font-size:13px;letter-spacing:1.2px;text-transform:uppercase;color:#e7dfe1}
.row4{display:grid;grid-template-columns:110px 150px 1fr 110px;gap:12px;align-items:end}
@media(max-width:760px){.row4{grid-template-columns:1fr 1fr}}
.toolbar{display:flex;gap:10px;flex-wrap:wrap;margin-bottom:14px}
.toolbar input{flex:1;min-width:180px}
.toolbar select{width:auto;min-width:150px}
table{width:100%;border-collapse:collapse;font-size:12.5px}
th{
  text-align:left;padding:10px 10px;font-size:10.5px;letter-spacing:1px;text-transform:uppercase;
  color:var(--dim);border-bottom:1px solid rgba(255,255,255,.09);white-space:nowrap;
}
td{padding:11px 10px;border-bottom:1px solid rgba(255,255,255,.05);vertical-align:middle}
tr:hover td{background:rgba(255,45,63,.045)}
.code{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12.5px;letter-spacing:.4px;color:#fff}
.pill{display:inline-block;padding:3px 9px;border-radius:999px;font-size:10.5px;font-weight:700;letter-spacing:.4px;white-space:nowrap}
.p-active{background:rgba(46,204,113,.14);color:#5de89a;border:1px solid rgba(46,204,113,.35)}
.p-unused{background:rgba(90,160,255,.13);color:#8fc3ff;border:1px solid rgba(90,160,255,.32)}
.p-expired{background:rgba(255,255,255,.06);color:#b9b0b3;border:1px solid rgba(255,255,255,.14)}
.p-blocked{background:rgba(255,45,63,.14);color:#ff8b96;border:1px solid rgba(255,45,63,.4)}
.acts{display:flex;gap:6px;flex-wrap:wrap}
.mono{font-family:ui-monospace,Menlo,monospace;font-size:11.5px;color:var(--dim)}
.scroll{overflow-x:auto}
.empty{padding:34px;text-align:center;color:var(--dim);font-size:13px}
.toast{
  position:fixed;right:18px;bottom:18px;z-index:99;display:flex;flex-direction:column;gap:8px;
}
.toast div{
  padding:12px 16px;border-radius:12px;font-size:13px;max-width:340px;
  background:rgba(20,20,24,.94); border:1px solid var(--line); color:#fff;
  box-shadow:0 18px 40px rgba(0,0,0,.6); animation:pop .18s ease;
}
.toast div.bad{border-color:rgba(255,45,63,.6);color:#ffb3ba}
@keyframes pop{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:none}}
.hide{display:none!important}
.foot{text-align:center;color:#5f575a;font-size:11px;margin-top:26px;letter-spacing:.4px}
.klist{display:flex;flex-wrap:wrap;gap:8px;margin-top:14px}
.klist code{
  padding:8px 11px;border-radius:10px;background:rgba(255,45,63,.10);
  border:1px solid rgba(255,45,63,.28);font-size:12.5px;color:#fff
}
@media(max-width:700px){
  thead{display:none}
  table,tbody,tr,td{display:block;width:100%}
  tr{
    border:1px solid rgba(255,255,255,.09); border-radius:14px;
    background:rgba(255,255,255,.028); margin-bottom:12px; padding:12px 14px;
  }
  tr:hover td{background:transparent}
  td{
    border:none; padding:5px 0; display:flex; justify-content:space-between;
    align-items:center; gap:12px; text-align:right;
  }
  td:before{
    content:attr(data-l); color:var(--dim); font-size:10.5px; letter-spacing:.8px;
    text-transform:uppercase; text-align:left; flex:0 0 84px;
  }
  td:last-child{padding-top:10px; border-top:1px solid rgba(255,255,255,.07); margin-top:6px}
  td:last-child:before{display:none}
  .acts{justify-content:flex-start}
  .wrap{padding:18px 12px 50px}
}
</style>
</head>
<body>
<div class="wrap">
  <div class="brand">
    <div class="logo">ASN</div>
    <div>
      <h1>ASN KEY ADMIN</h1>
      <p>Quản lý key · 24h reset · cấp mới tự động</p>
    </div>
    <div class="spacer"></div>
    <button class="btn ghost hide" id="logoutBtn" onclick="logout()">Đăng xuất</button>
  </div>

  <!-- login -->
  <div class="glass login" id="loginView">
    <h2>Đăng nhập quản trị</h2>
    <p>Nhập mật khẩu `ADMIN_PASSWORD` bạn đã đặt trên Render.</p>
    <label>Mật khẩu</label>
    <input id="pw" type="password" placeholder="••••••••" autocomplete="current-password"
           onkeydown="if(event.key==='Enter')login()">
    <div style="height:14px"></div>
    <button class="btn" style="width:100%" onclick="login()">Vào bảng điều khiển</button>
  </div>

  <!-- app -->
  <div id="appView" class="hide">
    <div class="chips" id="chips"></div>

    <div class="glass panel">
      <h3>Tạo key mới</h3>
      <div class="row4">
        <div>
          <label>Số lượng</label>
          <input id="cCount" type="number" value="5" min="1" max="200">
        </div>
        <div>
          <label>Hạn dùng</label>
          <select id="cHours" onchange="document.getElementById('cCustom').style.display=this.value==='custom'?'block':'none'">
            <option value="24" selected>24 giờ (mặc định)</option>
            <option value="12">12 giờ</option>
            <option value="48">48 giờ</option>
            <option value="72">72 giờ</option>
            <option value="168">7 ngày</option>
            <option value="720">30 ngày</option>
            <option value="custom">Tùy chỉnh…</option>
          </select>
        </div>
        <div>
          <label>Ghi chú (ai dùng / bán cho ai)</label>
          <input id="cNote" placeholder="vd: khách 06/12">
        </div>
        <div>
          <button class="btn" style="width:100%" onclick="createKeys()">Tạo</button>
        </div>
      </div>
      <div id="cCustom" style="display:none;margin-top:12px;max-width:220px">
        <label>Số giờ</label>
        <input id="cHoursCustom" type="number" value="24" min="1">
      </div>
      <div class="klist" id="newKeys"></div>
    </div>

    <div class="glass panel">
      <h3>Danh sách key</h3>
      <div class="toolbar">
        <input id="q" placeholder="Tìm key / Telegram ID / tên…" oninput="debounced()">
        <select id="fStatus" onchange="load()">
          <option value="">Tất cả</option>
          <option value="active">Đang dùng</option>
          <option value="unused">Chưa kích hoạt</option>
          <option value="expired">Hết hạn</option>
          <option value="blocked">Đã chặn</option>
        </select>
        <button class="btn ghost" onclick="load()">Tải lại</button>
        <button class="btn ghost" onclick="location.href='/api/export'">Sao lưu</button>
      </div>
      <div class="scroll">
        <table>
          <thead><tr>
            <th>Key</th><th>Trạng thái</th><th>Người dùng</th><th>Hết hạn</th><th>Lần dùng</th><th>Thao tác</th>
          </tr></thead>
          <tbody id="rows"></tbody>
        </table>
      </div>
      <div class="empty hide" id="empty">Chưa có key nào. Tạo ở trên trước.</div>
    </div>
    <div class="foot">ASN SMS BOT · key tự hết hạn sau 24h, người dùng phải nhập key mới</div>
  </div>
</div>
<div class="toast" id="toast"></div>

<script>
let KEY_CACHE = [];

function toast(msg, bad){
  const box = document.getElementById('toast');
  const el = document.createElement('div');
  if (bad) el.className = 'bad';
  el.textContent = msg;
  box.appendChild(el);
  setTimeout(()=>el.remove(), 3200);
}

async function api(path, opts){
  const res = await fetch(path, Object.assign({headers:{'content-type':'application/json'}}, opts||{}));
  if (res.status === 401){ showLogin(); throw new Error('401'); }
  let data = {};
  try { data = await res.json(); } catch(e){}
  if (!res.ok || data.ok === false) throw new Error(data.error || ('HTTP ' + res.status));
  return data;
}

function showLogin(){
  document.getElementById('loginView').classList.remove('hide');
  document.getElementById('appView').classList.add('hide');
  document.getElementById('logoutBtn').classList.add('hide');
}
function showApp(){
  document.getElementById('loginView').classList.add('hide');
  document.getElementById('appView').classList.remove('hide');
  document.getElementById('logoutBtn').classList.remove('hide');
}

async function login(){
  const pw = document.getElementById('pw').value;
  if (!pw) return toast('Nhập mật khẩu đã', true);
  try{
    await api('/api/login', {method:'POST', body: JSON.stringify({password: pw})});
    document.getElementById('pw').value = '';
    showApp(); load(); toast('Đăng nhập OK');
  }catch(e){ toast(e.message === '401' ? 'Sai mật khẩu' : e.message, true); }
}

async function logout(){
  try{ await api('/api/logout', {method:'POST', body:'{}'}); }catch(e){}
  showLogin();
}

function fmtDate(ts){
  if (!ts) return '—';
  const d = new Date(ts * 1000);
  const p = n => String(n).padStart(2,'0');
  return p(d.getDate())+'/'+p(d.getMonth()+1)+' '+p(d.getHours())+':'+p(d.getMinutes());
}
function fmtLeft(row){
  if (!row.activated_at) return '<span class="mono">chưa kích hoạt</span>';
  if (row.blocked) return '<span class="mono">bị chặn</span>';
  const ms = (row.expires_at||0)*1000 - Date.now();
  if (ms <= 0) return '<span class="mono">đã hết hạn</span>';
  const h = Math.floor(ms/3600000), m = Math.floor(ms%3600000/60000);
  return '<span class="mono">còn '+h+'h '+m+'m</span>';
}
function pill(row){
  const map = {active:'Đang dùng', unused:'Chưa dùng', expired:'Hết hạn', blocked:'Đã chặn'};
  return '<span class="pill p-'+row.status+'">'+(map[row.status]||row.status)+'</span>';
}

function renderChips(s){
  document.getElementById('chips').innerHTML =
    '<div class="chip hot"><b>'+s.active+'</b><span>đang dùng</span></div>' +
    '<div class="chip"><b>'+s.unused+'</b><span>chưa dùng</span></div>' +
    '<div class="chip"><b>'+s.expired+'</b><span>hết hạn</span></div>' +
    '<div class="chip"><b>'+s.users+'</b><span>người dùng</span></div>' +
    '<div class="chip"><b>'+s.total+'</b><span>tổng key</span></div>';
}

function renderRows(keys){
  const tb = document.getElementById('rows');
  tb.innerHTML = keys.map(function(r){
    const who = r.bound_uid
      ? '<div class="code">'+escapeHtml(r.bound_name||'')+'</div><div class="mono">'+r.bound_uid+'</div>'
      : '<span class="mono">—</span>';
    return '<tr>'+
      '<td data-l="Key"><div><div class="code">'+r.key+'</div><div class="mono">'+fmtDate(r.created_at)+'</div></div></td>'+
      '<td data-l="Trạng thái">'+pill(r)+'</td>'+
      '<td data-l="Người dùng">'+who+'</td>'+
      '<td data-l="Hết hạn">'+fmtLeft(r)+'</td>'+
      '<td data-l="Lần dùng" class="mono">'+(r.uses||0)+'</td>'+
      '<td><div class="acts">'+
        '<button class="btn ghost tiny" onclick="act(\''+r.key+'\',\'extend\')">+24h</button>'+
        '<button class="btn ghost tiny" onclick="act(\''+r.key+'\',\'extend\',168)">+7d</button>'+
        '<button class="btn ghost tiny" onclick="act(\''+r.key+'\',\'reset\')">Reset</button>'+
        '<button class="btn ghost tiny" onclick="copyKey(\''+r.key+'\')">Copy</button>'+
        '<button class="btn '+(r.blocked?'ghost':'danger')+' tiny" onclick="act(\''+r.key+'\',\''+(r.blocked?'unblock':'block')+'\')">'+(r.blocked?'Mở':'Chặn')+'</button>'+
        '<button class="btn danger tiny" onclick="act(\''+r.key+'\',\'delete\')">Xoá</button>'+
      '</div></td>'+
    '</tr>';
  }).join('');
  document.getElementById('empty').classList.toggle('hide', keys.length > 0);
}

function escapeHtml(s){
  return String(s).replace(/[&<>"']/g, function(c){
    return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c];
  });
}

let timer = null;
function debounced(){ clearTimeout(timer); timer = setTimeout(load, 320); }

async function load(){
  try{
    const q = encodeURIComponent(document.getElementById('q').value || '');
    const st = encodeURIComponent(document.getElementById('fStatus').value || '');
    const data = await api('/api/keys?q='+q+'&status='+st);
    KEY_CACHE = data.keys;
    renderChips(data.stats);
    renderRows(data.keys);
  }catch(e){ if (e.message !== '401') toast(e.message, true); }
}

async function createKeys(){
  const sel = document.getElementById('cHours').value;
  const hours = sel === 'custom'
    ? parseFloat(document.getElementById('cHoursCustom').value || '24')
    : parseFloat(sel);
  const body = {
    count: parseInt(document.getElementById('cCount').value || '1', 10),
    hours: hours,
    note: document.getElementById('cNote').value || ''
  };
  try{
    const data = await api('/api/create', {method:'POST', body: JSON.stringify(body)});
    document.getElementById('newKeys').innerHTML =
      data.keys.map(function(k){ return '<code onclick="copyKey(\''+k+'\')">'+k+'</code>'; }).join('');
    renderChips(data.stats); load();
    toast('Đã tạo '+data.keys.length+' key');
  }catch(e){ toast(e.message, true); }
}

async function act(key, action, hours){
  if (action === 'delete' && !confirm('Xoá key '+key+' ?')) return;
  const body = {key: key, action: action};
  if (hours) body.hours = hours;
  try{
    await api('/api/action', {method:'POST', body: JSON.stringify(body)});
    toast(action === 'extend' ? 'Đã gia hạn' : action === 'reset' ? 'Đã reset key' : 'Xong');
    load();
  }catch(e){ toast(e.message, true); }
}

function copyKey(k){
  navigator.clipboard.writeText(k).then(function(){ toast('Đã copy '+k); },
    function(){ toast(k); });
}

(async function boot(){
  try{
    const data = await api('/api/keys');
    showApp(); KEY_CACHE = data.keys; renderChips(data.stats); renderRows(data.keys);
  }catch(e){ showLogin(); }
})();
setInterval(function(){
  if (!document.getElementById('appView').classList.contains('hide')) load();
}, 15000);
</script>
</body>
</html>
"""
