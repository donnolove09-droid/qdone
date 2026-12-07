# -*- coding: utf-8 -*-
"""
intl_apis.py - gateway SMS quoc te (CN / US / RU / TH / BR / VN + global).

Moi gateway can key rieng trong keys.json hoac bien moi truong.
Gateway nao chua cau hinh -> tu dong bi bo qua (khong tinh la loi).

Dung tu runner:
    import intl_apis
    intl_apis.REGISTRY          # [(ten, ham)], giong apis.REGISTRY
    intl_apis.PROVIDERS         # metadata: quoc gia, field can, docs
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import time
import uuid
from urllib.parse import quote, urlencode

import requests

import keys

T = 20
DEFAULT_BODY = "Ma xac thuc cua ban la 123456"


# --------------------------------------------------------------------- util
def _pe(s):
    """percent-encode kieu RFC3986 (dung cho chu ky AliCloud)."""
    return quote(str(s), safe="~")


def _ok(detail):
    return True, str(detail)[:160]


def _no(detail):
    return False, str(detail)[:160]


def _j(r):
    try:
        return r.json()
    except Exception:
        return {"_raw": r.text[:200]}


# ================================================================== CHINA
def aliyun_send(n, c):
    params = {
        "AccessKeyId": c["key_id"],
        "Action": "SendSms",
        "Format": "JSON",
        "PhoneNumbers": n.e164,
        "RegionId": "cn-hangzhou",
        "SignName": c.get("sign", "ASN"),
        "SignatureMethod": "HMAC-SHA1",
        "SignatureNonce": uuid.uuid4().hex,
        "SignatureVersion": "1.0",
        "TemplateCode": c.get("template", "SMS_000000"),
        "TemplateParam": c.get("param", '{"code":"123456"}'),
        "Timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "Version": "2017-05-25",
    }
    canonical = "&".join("%s=%s" % (_pe(k), _pe(v)) for k, v in sorted(params.items()))
    sts = "GET&%2F&" + _pe(canonical)
    sig = base64.b64encode(hmac.new((c["secret"] + "&").encode(), sts.encode(), hashlib.sha1).digest()).decode()
    params["Signature"] = sig
    r = requests.get("https://dysmsapi.aliyuncs.com/", params=params, timeout=T)
    d = _j(r)
    if d.get("Code") == "OK":
        return _ok("BizId=%s" % d.get("BizId"))
    return _no("%s %s" % (d.get("Code"), d.get("Message")))


def aliyun_probe(c):
    import keys as _k
    save = c
    base = dict(save)
    params = {
        "AccessKeyId": base["key_id"], "Action": "QuerySendStatistics", "Format": "JSON",
        "RegionId": "cn-hangzhou", "SignatureMethod": "HMAC-SHA1",
        "SignatureNonce": uuid.uuid4().hex, "SignatureVersion": "1.0",
        "StartDate": time.strftime("%Y%m%d", time.gmtime(time.time() - 86400)),
        "EndDate": time.strftime("%Y%m%d", time.gmtime()),
        "PageIndex": 1, "PageSize": 10,
        "Timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "Version": "2017-05-25",
    }
    canonical = "&".join("%s=%s" % (_pe(k), _pe(v)) for k, v in sorted(params.items()))
    sig = base64.b64encode(hmac.new((base["secret"] + "&").encode(),
                                    ("GET&%2F&" + _pe(canonical)).encode(),
                                    hashlib.sha1).digest()).decode()
    params["Signature"] = sig
    r = requests.get("https://dysmsapi.aliyuncs.com/", params=params, timeout=T)
    d = _j(r)
    if d.get("Code") == "OK":
        return True, "key hợp lệ"
    if d.get("Code") in ("isv.AMOUNT_NOT_ENOUGH", "isv.OUT_OF_SERVICE"):
        return True, "key hợp lệ (hết tiền)"
    return False, "%s %s" % (d.get("Code"), d.get("Message"))


def tencent_send(n, c):
    host = "sms.tencentcloudapi.com"
    action, version = "SendSms", "2021-01-11"
    region = c.get("region", "ap-guangzhou")
    payload = json.dumps({
        "PhoneNumberSet": [n.e164],
        "SmsSdkAppId": c["sdk_app_id"],
        "SignName": c.get("sign", "ASN"),
        "TemplateId": c.get("template", "000000"),
        "TemplateParamSet": [c.get("param", "123456")],
    }, separators=(",", ":"))
    ts = int(time.time())
    date = time.strftime("%Y-%m-%d", time.gmtime(ts))
    ct = "application/json; charset=utf-8"
    creq = "POST\n/\n\ncontent-type:%s\nhost:%s\n\ncontent-type;host\n%s" % (
        ct, host, hashlib.sha256(payload.encode()).hexdigest())
    scope = "%s/sms/tc3_request" % date
    sts = "TC3-HMAC-SHA256\n%s\n%s\n%s" % (ts, scope, hashlib.sha256(creq.encode()).hexdigest())

    def _hm(k, m):
        return hmac.new(k, m.encode(), hashlib.sha256).digest()

    k = _hm(("TC3" + c["secret_key"]).encode(), date)
    k = _hm(k, "sms")
    k = _hm(k, "tc3_request")
    sig = hmac.new(k, sts.encode(), hashlib.sha256).hexdigest()
    headers = {
        "Authorization": "TC3-HMAC-SHA256 Credential=%s/%s, SignedHeaders=content-type;host, Signature=%s"
                         % (c["secret_id"], scope, sig),
        "Content-Type": ct, "Host": host,
        "X-TC-Action": action, "X-TC-Timestamp": str(ts),
        "X-TC-Version": version, "X-TC-Region": region,
    }
    r = requests.post("https://%s" % host, headers=headers, data=payload, timeout=T)
    d = _j(r).get("Response", {})
    if d.get("SendStatusSet"):
        s0 = d["SendStatusSet"][0]
        if s0.get("Code") == "Ok":
            return _ok("SerialNo=%s" % s0.get("SerialNo"))
        return _no("%s %s" % (s0.get("Code"), s0.get("Message")))
    e = d.get("Error") or {}
    return _no("%s %s" % (e.get("Code"), e.get("Message")))


def yunpian_send(n, c):
    r = requests.post("https://sms.yunpian.com/v2/sms/single_send.json",
                      data={"apikey": c["apikey"], "mobile": n.e164,
                            "text": c.get("text", "【ASN】" + DEFAULT_BODY)}, timeout=T)
    d = _j(r)
    if str(d.get("code")) == "0":
        return _ok("sid=%s" % d.get("sid"))
    return _no("%s %s" % (d.get("code"), d.get("msg") or d.get("detail")))


def yunpian_probe(c):
    r = requests.get("https://sms.yunpian.com/v2/user/get.json",
                     params={"apikey": c["apikey"]}, timeout=T)
    d = _j(r)
    if str(d.get("code")) == "0":
        return True, "balance=%s" % d.get("balance")
    return False, str(d.get("msg") or d.get("code"))


def submail_send(n, c):
    sig = hashlib.md5((c["appid"] + c["appkey"]).encode()).hexdigest()
    payload = {"appid": c["appid"], "signature": sig, "to": n.e164,
               "content": c.get("text", "【ASN】" + DEFAULT_BODY)}
    if c.get("project"):
        payload = {"appid": c["appid"], "signature": sig, "to": n.e164,
                   "project": c["project"], "vars": json.dumps({"code": "123456"})}
    r = requests.post("https://api-v4.mysubmail.com/sms/send.json", data=payload, timeout=T)
    d = _j(r)
    if str(d.get("status")) in ("1", "success"):
        return _ok("send_id=%s" % d.get("send_id"))
    return _no("%s %s" % (d.get("code"), d.get("msg")))


def sms253_send(n, c):
    r = requests.post("https://smssh1.253.com/msg/v1/send/json",
                      json={"account": c["account"], "password": c["password"],
                            "msg": c.get("text", DEFAULT_BODY),
                            "phone": n.e164.lstrip("+"), "report": "true"}, timeout=T)
    d = _j(r)
    if str(d.get("code")) == "0":
        return _ok("msgId=%s" % d.get("msgId"))
    return _no("%s %s" % (d.get("code"), d.get("errorMsg")))


def huawei_send(n, c):
    endpoint = c.get("endpoint", "https://smsapi.cn-north-4.myhuaweicloud.com:443")
    nonce = uuid.uuid4().hex
    created = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    digest = base64.b64encode(hashlib.sha256(
        (nonce + created + c["app_secret"]).encode()).digest()).decode()
    headers = {
        "Authorization": 'WSSE realm="SDP",profile="UsernameToken",type="Appkey"',
        "X-WSSE": 'UsernameToken Username="%s",PasswordDigest="%s",Nonce="%s",Created="%s"'
                  % (c["app_key"], digest, nonce, created),
        "Content-Type": "application/x-www-form-urlencoded",
    }
    data = {
        "from": c.get("sender", "ASN"),
        "to": n.e164.lstrip("+"),
        "templateId": c.get("template_id", ""),
        "templateParas": json.dumps([c.get("param", "123456")]),
    }
    r = requests.post(endpoint.rstrip("/") + "/sms/batchSendSms/v1",
                      headers=headers, data=data, timeout=T)
    d = _j(r)
    if r.status_code in (200, 201) and str(d.get("code", "000000")) == "000000":
        return _ok("result=%s" % str(d.get("result"))[:80])
    return _no("%s %s %s" % (r.status_code, d.get("code"), d.get("description")))


# ================================================================== RUSSIA
def smsru_send(n, c):
    params = {"api_id": c["api_id"], "to": n.e164.lstrip("+"),
              "msg": c.get("text", DEFAULT_BODY), "json": 1}
    if c.get("from"):
        params["from"] = c["from"]
    r = requests.get("https://sms.ru/sms/send", params=params, timeout=T)
    d = _j(r)
    if d.get("status") == "OK":
        one = (d.get("sms") or {}).get(n.e164.lstrip("+")) or {}
        if one.get("status") == "OK":
            return _ok("sms_id=%s" % one.get("sms_id"))
        return _no("%s %s" % (one.get("status_code"), one.get("status_text")))
    return _no("%s %s" % (d.get("status_code"), d.get("status_text")))


def smsru_probe(c):
    r = requests.get("https://sms.ru/my/balance",
                     params={"api_id": c["api_id"], "json": 1}, timeout=T)
    d = _j(r)
    if d.get("status") == "OK":
        return True, "balance=%s RUB" % d.get("balance")
    return False, str(d.get("status_text"))


def smsc_send(n, c):
    params = {"login": c["login"], "psw": c["password"],
              "phones": n.e164.lstrip("+"), "mes": c.get("text", DEFAULT_BODY),
              "fmt": 3, "charset": "utf-8"}
    if c.get("sender"):
        params["sender"] = c["sender"]
    r = requests.get("https://smsc.ru/sys/send.php", params=params, timeout=T)
    d = _j(r)
    if d.get("id"):
        return _ok("id=%s" % d.get("id"))
    return _no(str(d.get("error") or d)[:120])


def littlesms_send(n, c):
    r = requests.post("https://littlesms.ru/api/message/send",
                      data={"user": c["user"], "apikey": c["apikey"],
                            "recipient": n.e164.lstrip("+"),
                            "message": c.get("text", DEFAULT_BODY)}, timeout=T)
    d = _j(r)
    if d.get("success") or d.get("result") == "success":
        return _ok(str(d)[:80])
    return _no(str(d)[:120])


def devino_send(n, c):
    a = requests.get("https://integrationapi.net/rest/User/Authorize",
                     params={"login": c["login"], "password": c["password"]}, timeout=T)
    session = (a.text or "").strip().strip('"')
    if a.status_code != 200 or not session:
        return _no("auth %s" % a.status_code)
    r = requests.post("https://integrationapi.net/rest/Sms/Send",
                      params={"sessionId": session, "sourceAddress": c.get("sender", "ASN"),
                              "destinationAddress": n.e164.lstrip("+"),
                              "data": c.get("text", DEFAULT_BODY),
                              "validity": 60}, timeout=T)
    if r.status_code == 200 and (r.text or "").strip().strip('"'):
        return _ok("id=%s" % (r.text or "").strip()[:40])
    return _no("send %s %s" % (r.status_code, r.text[:120]))


# ================================================================ THAILAND
def thaibulksms_send(n, c):
    r = requests.post("https://api.thaibulksms.com/sms",
                      auth=(c["api_key"], c["api_secret"]),
                      data={"msisdn": n.e164.lstrip("+"),
                            "message": c.get("text", DEFAULT_BODY),
                            "sender": c.get("sender", "")}, timeout=T)
    d = _j(r)
    if r.status_code in (200, 201):
        return _ok(json.dumps(d, ensure_ascii=False)[:120])
    return _no("%s %s" % (r.status_code, json.dumps(d, ensure_ascii=False)[:110]))


def thaibulksms_probe(c):
    r = requests.get("https://api.thaibulksms.com/credit", auth=(c["api_key"], c["api_secret"]), timeout=T)
    d = _j(r)
    if r.status_code == 200:
        return True, "credit=%s" % d.get("credit")
    return False, "%s %s" % (r.status_code, str(d)[:100])


def smsmkt_send(n, c):
    r = requests.post("https://portal.smsmkt.com/v2/send_message",
                      headers={"Authorization": "Bearer %s" % c["token"]},
                      json={"phone": n.e164.lstrip("+"), "message": c.get("text", DEFAULT_BODY),
                            "sender": c.get("sender", "SMSMKT")}, timeout=T)
    d = _j(r)
    if r.status_code in (200, 201) and not d.get("error"):
        return _ok(json.dumps(d, ensure_ascii=False)[:120])
    return _no("%s %s" % (r.status_code, json.dumps(d, ensure_ascii=False)[:110]))


# =================================================================== BRAZIL
def zenvia_send(n, c):
    r = requests.post("https://api.zenvia.com/v2/channels/sms/messages",
                      headers={"X-API-TOKEN": c["token"], "Content-Type": "application/json"},
                      json={"from": c.get("from", "ASN"),
                            "to": n.e164.lstrip("+"),
                            "contents": [{"type": "text", "text": c.get("text", DEFAULT_BODY)}]},
                      timeout=T)
    d = _j(r)
    if r.status_code in (200, 201) and d.get("id"):
        return _ok("id=%s" % d.get("id"))
    return _no("%s %s" % (r.status_code, json.dumps(d, ensure_ascii=False)[:110]))


def comtele_send(n, c):
    r = requests.post("https://api.comtele.com.br/v1/sms/send",
                      headers={"auth-key": c["api_key"], "Content-Type": "application/json"},
                      json={"sender": c.get("sender", "ASN"),
                            "content": c.get("text", DEFAULT_BODY),
                            "receivers": [n.e164.lstrip("+")]}, timeout=T)
    d = _j(r)
    if r.status_code in (200, 201):
        return _ok(json.dumps(d, ensure_ascii=False)[:120])
    return _no("%s %s" % (r.status_code, json.dumps(d, ensure_ascii=False)[:110]))


# ================================================================== VIETNAM
def speedsms_send(n, c):
    r = requests.post("https://api.speedsms.vn/index.php/sms/send",
                      auth=(c["token"], ""),
                      json={"to": [n.e164.lstrip("+")], "content": c.get("text", DEFAULT_BODY),
                            "sms_type": 2, "sender": c.get("sender", "")}, timeout=T)
    d = _j(r)
    if d.get("status") == "success":
        return _ok("tranId=%s" % d.get("tranId"))
    return _no("%s %s" % (d.get("code"), d.get("message") or d.get("error")))


def speedsms_probe(c):
    r = requests.get("https://api.speedsms.vn/index.php/user/balance", auth=(c["token"], ""), timeout=T)
    d = _j(r)
    if d.get("status") == "success":
        return True, "balance=%s" % d.get("balance")
    return False, str(d)[:100]


def esms_send(n, c):
    r = requests.post("https://esms.vn/SMSApi/send",
                      json={"ApiKey": c["api_key"], "SecretKey": c["secret_key"],
                            "Phone": n.e164.lstrip("+").replace("84", "0", 1),
                            "Content": c.get("text", DEFAULT_BODY),
                            "Brandname": c.get("brandname", "ASN"),
                            "SmsType": c.get("sms_type", "2"), "IsUnicode": "0"}, timeout=T)
    d = _j(r)
    if str(d.get("CodeResult")) == "100":
        return _ok("SMSID=%s" % d.get("SMSID"))
    return _no("%s %s" % (d.get("CodeResult"), d.get("ErrorMessage")))


def vietguys_send(n, c):
    r = requests.post("https://api.vietguys.biz/api/send",
                      data={"username": c["username"], "password": c["password"],
                            "msg": c.get("text", DEFAULT_BODY),
                            "phone": n.e164.lstrip("+"),
                            "brandname": c.get("brandname", "ASN")}, timeout=T)
    body = (r.text or "").strip()
    if r.status_code == 200 and "error" not in body.lower() and body:
        return _ok(body[:100])
    return _no("%s %s" % (r.status_code, body[:110]))


def stringee_send(n, c):
    def b64(b):
        return base64.urlsafe_b64encode(b).rstrip(b"=").decode()

    head = b64(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    payload = b64(json.dumps({"iss": c["sid"], "exp": int(time.time()) + 3600},
                             separators=(",", ":")).encode())
    sig = b64(hmac.new(c["secret"].encode(), ("%s.%s" % (head, payload)).encode(),
                       hashlib.sha256).digest())
    jwt = "%s.%s.%s" % (head, payload, sig)
    r = requests.post("https://api.stringee.com/v1/sms/send",
                      headers={"X-STRINGEE-AUTH": jwt, "Content-Type": "application/json"},
                      json={"from": c.get("from_number", "ASN"), "to": n.e164.lstrip("+"),
                            "text": c.get("text", DEFAULT_BODY)}, timeout=T)
    d = _j(r)
    if r.status_code == 200 and (d.get("r") == 0 or d.get("status") == 0 or "id" in d):
        return _ok(json.dumps(d, ensure_ascii=False)[:110])
    return _no("%s %s" % (r.status_code, json.dumps(d, ensure_ascii=False)[:110]))


# =================================================================== GLOBAL
def twilio_send(n, c):
    sid, tok = c["sid"], c["token"]
    r = requests.post("https://api.twilio.com/2010-04-01/Accounts/%s/Messages.json" % sid,
                      auth=(sid, tok),
                      data={"To": n.e164, "From": c.get("from", ""),
                            "Body": c.get("text", DEFAULT_BODY)}, timeout=T)
    d = _j(r)
    if r.status_code in (200, 201) and d.get("sid"):
        return _ok("sid=%s" % d["sid"])
    return _no("%s %s" % (r.status_code, d.get("message") or d))


def twilio_probe(c):
    r = requests.get("https://api.twilio.com/2010-04-01/Accounts/%s.json" % c["sid"],
                     auth=(c["sid"], c["token"]), timeout=T)
    d = _j(r)
    if r.status_code == 200:
        return True, "status=%s type=%s" % (d.get("status"), d.get("type"))
    return False, "%s %s" % (r.status_code, d.get("message"))


def vonage_send(n, c):
    r = requests.post("https://rest.nexmo.com/sms/json",
                      data={"api_key": c["key"], "api_secret": c["secret"],
                            "to": n.e164.lstrip("+"), "from": c.get("from", "ASN"),
                            "text": c.get("text", DEFAULT_BODY)}, timeout=T)
    msgs = (_j(r).get("messages") or [{}])[0]
    if str(msgs.get("status")) == "0":
        return _ok("id=%s" % msgs.get("message-id"))
    return _no("%s %s" % (msgs.get("status"), msgs.get("error-text")))


def vonage_probe(c):
    r = requests.get("https://rest.nexmo.com/account/get-balance",
                     params={"api_key": c["key"], "api_secret": c["secret"]}, timeout=T)
    d = _j(r)
    if r.status_code == 200 and "value" in d:
        return True, "balance=%s EUR" % d.get("value")
    return False, str(d)[:100]


def plivo_send(n, c):
    r = requests.post("https://api.plivo.com/v1/Account/%s/Message/" % c["auth_id"],
                      auth=(c["auth_id"], c["auth_token"]),
                      json={"src": c.get("from", ""), "dst": n.e164,
                            "text": c.get("text", DEFAULT_BODY)}, timeout=T)
    d = _j(r)
    if r.status_code in (200, 201) and d.get("message_uuid"):
        return _ok("uuid=%s" % d["message_uuid"][0])
    return _no("%s %s" % (r.status_code, d.get("error") or d))


def sinch_send(n, c):
    r = requests.post("https://sms.api.sinch.com/xms/v1/%s/batches" % c["service_plan_id"],
                      headers={"Authorization": "Bearer %s" % c["token"]},
                      json={"from": c.get("from", "ASN"), "to": [n.e164],
                            "body": c.get("text", DEFAULT_BODY)}, timeout=T)
    d = _j(r)
    if r.status_code in (200, 201) and d.get("id"):
        return _ok("id=%s" % d["id"])
    return _no("%s %s" % (r.status_code, d.get("text") or d))


def telnyx_send(n, c):
    r = requests.post("https://api.telnyx.com/v2/messages",
                      headers={"Authorization": "Bearer %s" % c["api_key"]},
                      json={"from": c.get("from", ""), "to": n.e164,
                            "text": c.get("text", DEFAULT_BODY)}, timeout=T)
    d = _j(r)
    if r.status_code in (200, 201) and (d.get("data") or {}).get("id"):
        return _ok("id=%s" % d["data"]["id"])
    return _no("%s %s" % (r.status_code, json.dumps(d, ensure_ascii=False)[:110]))


def telnyx_probe(c):
    r = requests.get("https://api.telnyx.com/v2/balance",
                     headers={"Authorization": "Bearer %s" % c["api_key"]}, timeout=T)
    d = _j(r)
    if r.status_code == 200:
        return True, "balance=%s" % (d.get("data") or {}).get("balance")
    return False, "%s %s" % (r.status_code, str(d)[:100])


def messagebird_send(n, c):
    r = requests.post("https://rest.messagebird.com/messages",
                      headers={"Authorization": "AccessKey %s" % c["access_key"]},
                      data={"originator": c.get("from", "ASN"), "recipients": n.e164,
                            "body": c.get("text", DEFAULT_BODY)}, timeout=T)
    d = _j(r)
    if r.status_code in (200, 201) and d.get("id"):
        return _ok("id=%s" % d["id"])
    return _no("%s %s" % (r.status_code, str(d.get("errors") or d)[:110]))


def messagebird_probe(c):
    r = requests.get("https://rest.messagebird.com/balance",
                     headers={"Authorization": "AccessKey %s" % c["access_key"]}, timeout=T)
    d = _j(r)
    if r.status_code == 200:
        return True, "amount=%s" % d.get("amount")
    return False, "%s %s" % (r.status_code, str(d)[:100])


def infobip_send(n, c):
    base = c.get("base_url", "").strip().rstrip("/")
    r = requests.post(base + "/sms/2/text/advanced",
                      headers={"Authorization": "App %s" % c["api_key"],
                               "Content-Type": "application/json"},
                      json={"messages": [{"destinations": [{"to": n.e164.lstrip("+")}],
                                          "from": c.get("from", "ASN"),
                                          "text": c.get("text", DEFAULT_BODY)}]}, timeout=T)
    d = _j(r)
    if r.status_code == 200 and d.get("messages"):
        m0 = d["messages"][0]
        if m0.get("status", {}).get("groupName") == "PENDING" or m0.get("messageId"):
            return _ok("messageId=%s" % m0.get("messageId"))
        return _no(str(m0.get("status"))[:110])
    return _no("%s %s" % (r.status_code, json.dumps(d, ensure_ascii=False)[:110]))


def clicksend_send(n, c):
    r = requests.post("https://rest.clicksend.com/v3/sms/send",
                      auth=(c["username"], c["api_key"]),
                      json={"messages": [{"source": "asn", "body": c.get("text", DEFAULT_BODY),
                                          "to": n.e164}]}, timeout=T)
    d = _j(r)
    if r.status_code == 200 and str(d.get("http_code")) == "200":
        return _ok("ok")
    return _no("%s %s" % (r.status_code, str(d.get("response_msg") or d)[:110]))


def bulksms_send(n, c):
    r = requests.post("https://api.bulksms.com/v1/messages",
                      auth=(c["token_id"], c["token_secret"]),
                      json={"to": n.e164, "body": c.get("text", DEFAULT_BODY)}, timeout=T)
    d = _j(r)
    if r.status_code in (200, 201) and d.get("id"):
        return _ok("id=%s" % d["id"])
    return _no("%s %s" % (r.status_code, str(d.get("detail") or d)[:110]))


# ================================================================ metadata
class Provider(object):
    def __init__(self, name, title, countries, send, probe=None, note="", docs=""):
        self.name = name
        self.title = title
        self.countries = countries
        self.send = send
        self.probe = probe
        self.note = note
        self.docs = docs

    def configured(self):
        return keys.configured(self.name)

    def covers(self, iso):
        return "*" in self.countries or iso in self.countries


PROVIDERS = [
    # ---- Trung Quoc
    Provider("aliyun", "Aliyun SMS (阿里云)", ["CN"], aliyun_send, aliyun_probe,
             docs="dysmsapi.aliyuncs.com"),
    Provider("tencent", "Tencent Cloud SMS (腾讯云)", ["CN"], tencent_send,
             docs="sms.tencentcloudapi.com"),
    Provider("yunpian", "YunPian (云片)", ["CN"], yunpian_send, yunpian_probe,
             docs="sms.yunpian.com"),
    Provider("submail", "SubMail (赛邮)", ["CN"], submail_send, docs="api-v4.mysubmail.com"),
    Provider("sms253", "253 Cloud (创蓝)", ["CN"], sms253_send, docs="smssh1.253.com"),
    Provider("huawei", "Huawei Cloud SMS (华为云)", ["CN"], huawei_send, docs="smsapi.*.myhuaweicloud.com"),

    # ---- Nga
    Provider("smsru", "SMS.RU", ["RU"], smsru_send, smsru_probe, docs="sms.ru"),
    Provider("smsc", "SMSC.RU", ["RU"], smsc_send, docs="smsc.ru"),
    Provider("littlesms", "LittleSMS", ["RU"], littlesms_send, docs="littlesms.ru"),
    Provider("devino", "Devino Telecom", ["RU"], devino_send, docs="integrationapi.net"),

    # ---- Thai Lan
    Provider("thaibulksms", "ThaiBulkSMS", ["TH"], thaibulksms_send, thaibulksms_probe,
             docs="api.thaibulksms.com"),
    Provider("smsmkt", "SMSMKT", ["TH"], smsmkt_send, docs="portal.smsmkt.com",
             note="path API có thể khác theo tài khoản, xem /providers để biết"),

    # ---- Brazil
    Provider("zenvia", "Zenvia", ["BR"], zenvia_send, docs="api.zenvia.com"),
    Provider("comtele", "Comtele", ["BR"], comtele_send, docs="api.comtele.com.br"),

    # ---- Viet Nam
    Provider("speedsms", "SpeedSMS", ["VN"], speedsms_send, speedsms_probe, docs="api.speedsms.vn"),
    Provider("esms", "eSMS.vn", ["VN"], esms_send, docs="esms.vn/SMSApi"),
    Provider("vietguys", "VietGuys", ["VN"], vietguys_send, docs="api.vietguys.biz"),
    Provider("stringee", "Stringee", ["VN"], stringee_send, docs="api.stringee.com"),

    # ---- Global (gửi được mọi nước)
    Provider("twilio", "Twilio", ["*"], twilio_send, twilio_probe, docs="api.twilio.com"),
    Provider("vonage", "Vonage (Nexmo)", ["*"], vonage_send, vonage_probe, docs="rest.nexmo.com"),
    Provider("plivo", "Plivo", ["*"], plivo_send, docs="api.plivo.com"),
    Provider("sinch", "Sinch", ["*"], sinch_send, docs="sms.api.sinch.com"),
    Provider("telnyx", "Telnyx", ["*"], telnyx_send, telnyx_probe, docs="api.telnyx.com"),
    Provider("messagebird", "MessageBird", ["*"], messagebird_send, messagebird_probe,
             docs="rest.messagebird.com"),
    Provider("infobip", "Infobip", ["*"], infobip_send, docs="<base_url>/sms/2/text/advanced"),
    Provider("clicksend", "ClickSend", ["*"], clicksend_send, docs="rest.clicksend.com"),
    Provider("bulksms", "BulkSMS.com", ["*"], bulksms_send, docs="api.bulksms.com"),
]

BY_NAME = {p.name: p for p in PROVIDERS}


def _make_runner(p):
    def run(num):
        # loi mang / timeout -> de exception noi len, runner se dem vao ERR
        ok, detail = p.send(num, keys.get(p.name))
        print(("✅ THÀNH CÔNG " if ok else "❌ THẤT BẠI ") + "%s %s" % (p.name, detail))
    run.__name__ = p.name
    return run


REGISTRY = [(p.name, _make_runner(p)) for p in PROVIDERS]
FUNCS = dict(REGISTRY)


def get(name):
    return FUNCS.get(name)


def total():
    return len(REGISTRY)


def configured_names():
    return [p.name for p in PROVIDERS if p.configured()]


def by_country(iso):
    return [p for p in PROVIDERS if p.covers(iso)]
