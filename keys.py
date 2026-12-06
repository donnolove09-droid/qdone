# -*- coding: utf-8 -*-
"""
keys.py - doc cau hinh cho cac gateway quoc te.

Thu tu uu tien:
    1. bien moi truong (deploy Render / Docker)  <- khuyen dung
    2. file keys.json trong DATA_DIR hoac thu muc hien tai

Vi du keys.json:
{
  "twilio":   {"sid": "ACxxx", "token": "xxx", "from": "+12025550100"},
  "vonage":   {"key": "xxx", "secret": "xxx", "from": "ASN"},
  "aliyun":   {"key_id": "LTAIxxx", "secret": "xxx", "sign": "ASN", "template": "SMS_123"},
  "speedsms": {"token": "xxx", "sender": "ASN"},
  ...
}

Gateway nao thieu field bat buoc -> tu dong bi bo qua, khong gay loi.
"""
from __future__ import annotations

import json
import os
import threading

_LOCK = threading.Lock()
_CACHE = {"file": None, "mtime": 0, "data": {}}

# ten field -> ten bien moi truong
ENV = {
    "twilio":     {"sid": "TWILIO_SID", "token": "TWILIO_TOKEN", "from": "TWILIO_FROM"},
    "vonage":     {"key": "VONAGE_KEY", "secret": "VONAGE_SECRET", "from": "VONAGE_FROM"},
    "plivo":      {"auth_id": "PLIVO_AUTH_ID", "auth_token": "PLIVO_AUTH_TOKEN", "from": "PLIVO_FROM"},
    "sinch":      {"service_plan_id": "SINCH_PLAN_ID", "token": "SINCH_TOKEN", "from": "SINCH_FROM"},
    "telnyx":     {"api_key": "TELNYX_API_KEY", "from": "TELNYX_FROM"},
    "messagebird": {"access_key": "MESSAGEBIRD_KEY", "from": "MESSAGEBIRD_FROM"},
    "infobip":    {"base_url": "INFOBIP_BASE_URL", "api_key": "INFOBIP_API_KEY", "from": "INFOBIP_FROM"},
    "clicksend":  {"username": "CLICKSEND_USERNAME", "api_key": "CLICKSEND_API_KEY", "from": "CLICKSEND_FROM"},
    "bulksms":    {"token_id": "BULKSMS_TOKEN_ID", "token_secret": "BULKSMS_TOKEN_SECRET", "from": "BULKSMS_FROM"},
    "aliyun":     {"key_id": "ALIYUN_KEY_ID", "secret": "ALIYUN_SECRET", "sign": "ALIYUN_SIGN", "template": "ALIYUN_TEMPLATE"},
    "tencent":    {"secret_id": "TENCENT_SECRET_ID", "secret_key": "TENCENT_SECRET_KEY", "sdk_app_id": "TENCENT_SDK_APP_ID", "sign": "TENCENT_SIGN", "template": "TENCENT_TEMPLATE", "region": "TENCENT_REGION"},
    "yunpian":    {"apikey": "YUNPIAN_APIKEY"},
    "submail":    {"appid": "SUBMAIL_APPID", "appkey": "SUBMAIL_APPKEY", "sign": "SUBMAIL_SIGN", "project": "SUBMAIL_PROJECT"},
    "sms253":     {"account": "SMS253_ACCOUNT", "password": "SMS253_PASSWORD"},
    "huawei":     {"app_key": "HUAWEI_APP_KEY", "app_secret": "HUAWEI_APP_SECRET", "sender": "HUAWEI_SENDER", "template_id": "HUAWEI_TEMPLATE_ID", "endpoint": "HUAWEI_ENDPOINT"},
    "smsru":      {"api_id": "SMSRU_API_ID", "from": "SMSRU_FROM"},
    "smsc":       {"login": "SMSC_LOGIN", "password": "SMSC_PASSWORD", "sender": "SMSC_SENDER"},
    "littlesms":  {"user": "LITTLESMS_USER", "apikey": "LITTLESMS_APIKEY", "sender": "LITTLESMS_SENDER"},
    "devino":     {"login": "DEVINO_LOGIN", "password": "DEVINO_PASSWORD", "sender": "DEVINO_SENDER"},
    "thaibulksms": {"api_key": "THAIBULKSMS_API_KEY", "api_secret": "THAIBULKSMS_API_SECRET", "sender": "THAIBULKSMS_SENDER"},
    "smsmkt":     {"token": "SMSMKT_TOKEN", "sender": "SMSMKT_SENDER"},
    "zenvia":     {"token": "ZENVIA_TOKEN", "from": "ZENVIA_FROM"},
    "comtele":    {"api_key": "COMTELE_API_KEY", "sender": "COMTELE_SENDER"},
    "speedsms":   {"token": "SPEEDSMS_TOKEN", "sender": "SPEEDSMS_SENDER"},
    "esms":       {"api_key": "ESMS_API_KEY", "secret_key": "ESMS_SECRET_KEY", "brandname": "ESMS_BRANDNAME", "sms_type": "ESMS_SMS_TYPE"},
    "vietguys":   {"username": "VIETGUYS_USERNAME", "password": "VIETGUYS_PASSWORD", "brandname": "VIETGUYS_BRANDNAME"},
    "stringee":   {"sid": "STRINGEE_SID", "secret": "STRINGEE_SECRET", "from_number": "STRINGEE_FROM"},
}

# field khong bat buoc (co gia tri mac dinh)
OPTIONAL = {"from", "sender", "sign", "template", "region", "brandname", "sms_type",
            "project", "endpoint", "template_id", "from_number"}


def _path():
    d = os.environ.get("DATA_DIR", "").strip()
    for cand in (os.environ.get("KEYS_FILE", "").strip(),
                 os.path.join(d, "keys.json") if d else "",
                 os.path.join(os.path.dirname(os.path.abspath(__file__)), "keys.json")):
        if cand and os.path.exists(cand):
            return cand
    return None


def _read_file():
    p = _path()
    if not p:
        return {}
    try:
        m = os.path.getmtime(p)
    except OSError:
        return {}
    with _LOCK:
        if _CACHE["file"] == p and _CACHE["mtime"] == m:
            return _CACHE["data"]
    try:
        data = json.load(open(p, encoding="utf-8"))
        if not isinstance(data, dict):
            data = {}
    except Exception:
        data = {}
    with _LOCK:
        _CACHE.update({"file": p, "mtime": m, "data": data})
    return data


def get(name):
    """Tra ve dict cau hinh cua gateway (da tron env + file). Rong neu khong co."""
    envmap = ENV.get(name, {})
    out = {}
    file_data = _read_file().get(name) or {}
    if isinstance(file_data, dict):
        out.update({k: v for k, v in file_data.items() if v not in (None, "")})
    for field, envname in envmap.items():
        val = os.environ.get(envname, "").strip()
        if val:
            out[field] = val
    return out


def configured(name):
    """Du field bat buoc chua?"""
    cfg = get(name)
    for field in ENV.get(name, {}):
        if field in OPTIONAL:
            continue
        if not cfg.get(field):
            return False
    return True


def missing(name):
    cfg = get(name)
    return [f for f in ENV.get(name, {}) if f not in OPTIONAL and not cfg.get(f)]


def file_path():
    return _path()
