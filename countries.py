# -*- coding: utf-8 -*-
"""
countries.py - nhan dien quoc gia tu so dien thoai, chuan hoa E.164.

    from countries import parse
    n = parse("09877111111")     # Num(cc='84', e164='+84987711111', country='VN')
    n = parse("+8613800138000")  # country='CN'
    n = parse("12025550123")     # country='US'

Num co:
    cc       ma quoc gia (khong co dau +)
    country  ISO2
    e164     +84987711111   -> dung cho gateway quoc te
    national 09877111111    -> dung cho cac API noi dia VN
    display  ban hien thi
"""
from __future__ import annotations

import re

# ma quoc gia -> ISO2  (uu tien ma dai truoc khi so khop)
DIAL = {
    "84": "VN", "86": "CN", "1": "US", "7": "RU", "66": "TH", "55": "BR",
    "62": "ID", "60": "MY", "63": "PH", "65": "SG", "91": "IN", "234": "NG",
    "966": "SA", "971": "AE", "90": "TR", "52": "MX", "54": "AR", "57": "CO",
    "880": "BD", "92": "PK", "81": "JP", "82": "KR", "886": "TW", "852": "HK",
    "856": "LA", "855": "KH", "95": "MM", "49": "DE", "44": "GB", "33": "FR",
    "61": "AU", "27": "ZA", "20": "EG", "380": "UA", "48": "PL", "39": "IT",
    "34": "ES", "31": "NL", "46": "SE", "47": "NO", "45": "DK", "358": "FI",
}

NAME_VI = {
    "VN": "Việt Nam", "CN": "Trung Quốc", "US": "Mỹ", "RU": "Nga", "TH": "Thái Lan",
    "BR": "Brazil", "ID": "Indonesia", "MY": "Malaysia", "PH": "Philippines",
    "SG": "Singapore", "IN": "Ấn Độ", "NG": "Nigeria", "SA": "Ả Rập Xê-út",
    "AE": "UAE", "TR": "Thổ Nhĩ Kỳ", "MX": "Mexico", "AR": "Argentina",
    "CO": "Colombia", "BD": "Bangladesh", "PK": "Pakistan", "JP": "Nhật",
    "KR": "Hàn Quốc", "TW": "Đài Loan", "HK": "Hồng Kông", "LA": "Lào",
    "KH": "Campuchia", "MM": "Myanmar", "DE": "Đức", "GB": "Anh", "FR": "Pháp",
    "AU": "Úc", "ZA": "Nam Phi", "EG": "Ai Cập", "UA": "Ukraine", "PL": "Ba Lan",
    "IT": "Ý", "ES": "Tây Ban Nha", "NL": "Hà Lan", "SE": "Thụy Điển",
    "NO": "Na Uy", "DK": "Đan Mạch", "FI": "Phần Lan",
}

FLAG = {
    "VN": "🇻🇳", "CN": "🇨🇳", "US": "🇺🇸", "RU": "🇷🇺", "TH": "🇹🇭", "BR": "🇧🇷",
    "ID": "🇮🇩", "MY": "🇲🇾", "PH": "🇵🇭", "SG": "🇸🇬", "IN": "🇮🇳", "NG": "🇳🇬",
    "SA": "🇸🇦", "AE": "🇦🇪", "TR": "🇹🇷", "MX": "🇲🇽", "AR": "🇦🇷", "CO": "🇨🇴",
    "BD": "🇧🇩", "PK": "🇵🇰", "JP": "🇯🇵", "KR": "🇰🇷", "TW": "🇹🇼", "HK": "🇭🇰",
    "LA": "🇱🇦", "KH": "🇰🇭", "MM": "🇲🇲", "DE": "🇩🇪", "GB": "🇬🇧", "FR": "🇫🇷",
    "AU": "🇦🇺", "ZA": "🇿🇦", "EG": "🇪🇬", "UA": "🇺🇦", "PL": "🇵🇱", "IT": "🇮🇹",
    "ES": "🇪🇸", "NL": "🇳🇱", "SE": "🇸🇪", "NO": "🇳🇴", "DK": "🇩🇰", "FI": "🇫🇮",
}

_CC_BY_LEN = sorted(DIAL.keys(), key=len, reverse=True)

# do dai hop le cua phan so (sau ma quoc gia)
_MIN_NATIONAL = 6
_MAX_NATIONAL = 12


class Num(object):
    __slots__ = ("cc", "country", "e164", "national", "display")

    def __init__(self, cc, country, e164, national, display):
        self.cc = cc
        self.country = country
        self.e164 = e164
        self.national = national
        self.display = display

    @property
    def name(self):
        return NAME_VI.get(self.country, self.country)

    def __str__(self):
        return self.e164

    def __repr__(self):
        return "<Num %s %s>" % (self.country, self.e164)


def _vn_national(digits_after_cc):
    # 84 + 987711111 -> 0987711111
    if digits_after_cc.startswith("0"):
        return digits_after_cc
    return "0" + digits_after_cc


def parse(raw):
    """Tra ve Num hoac None neu khong hop le."""
    if not raw:
        return None
    s = str(raw).strip()
    plus = s.startswith("+")
    digits = re.sub(r"[^\d]", "", s)
    if not digits or len(digits) < 7 or len(digits) > 17:
        return None

    # 00 84... (dang quoc te cu)
    if not plus and digits.startswith("00"):
        digits = digits[2:]

    # so noi dia VN: bat dau bang 0
    if not plus and digits.startswith("0"):
        nat = digits
        if 9 <= len(nat) <= 11:
            return Num("84", "VN", "+84" + nat[1:], nat, "+84" + nat[1:])
        return None

    # thu khop ma quoc gia
    for cc in _CC_BY_LEN:
        if digits.startswith(cc):
            nat = digits[len(cc):]
            if _MIN_NATIONAL <= len(nat) <= _MAX_NATIONAL:
                iso = DIAL[cc]
                if iso == "VN":
                    return Num(cc, "VN", "+" + digits, _vn_national(nat), "+" + digits)
                if iso in ("US", "CA") and len(nat) != 10:
                    continue
                return Num(cc, iso, "+" + digits, nat, "+" + digits)

    # khong nhan ra -> coi nhu VN neu do dai hop le
    if 9 <= len(digits) <= 11 and not digits.startswith("0"):
        nat = "0" + digits
        return Num("84", "VN", "+84" + digits, nat, "+84" + digits)
    return None


def label(iso):
    return "%s %s" % (FLAG.get(iso, ""), NAME_VI.get(iso, iso))
