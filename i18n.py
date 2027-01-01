"""Language support for N.I.X Economy.

All visible text lives in lang/<code>.json. To add a language, copy lang/en.json to e.g. lang/es.json,
translate the values (keep the keys and the {placeholders}), and pick it in the language menu.
Missing keys fall back to English.
"""
import datetime as dt
import re
import json
import os

from paths import RESOURCE_DIR

LANG_DIR = os.path.join(RESOURCE_DIR, "lang")
FALLBACK = "en"

_texts = {}
_fallback = {}
_code = FALLBACK


def _load(code):
    with open(os.path.join(LANG_DIR, f"{code}.json"), encoding="utf-8") as f:
        return json.load(f)


def available():
    """{code: language name} for every file in lang/."""
    result = {}
    for name in sorted(os.listdir(LANG_DIR)):
        if name.endswith(".json"):
            code = name[:-5]
            try:
                result[code] = _load(code).get("_language_name", code)
            except (OSError, ValueError):
                pass
    return result


def set_language(code):
    global _texts, _fallback, _code
    _fallback = _load(FALLBACK)
    try:
        _texts = _load(code)
        _code = code
    except (OSError, ValueError):
        _texts, _code = _fallback, FALLBACK
    return _code


def language():
    return _code


def t(key, **kwargs):
    text = _texts.get(key, _fallback.get(key, key))
    return text.format(**kwargs) if kwargs else text


# --- formatting -------------------------------------------------------------

def fmt_number(n, sign=False):
    """7255582 -> '7,255,582' (en) / '7 255 582' (no, fr) / '7.255.582' (de)."""
    sep = t("_thousands_sep")
    text = f"{abs(int(round(n))):,}".replace(",", sep)
    if n < 0:
        return "−" + text
    return ("+" + text) if (sign and n > 0) else text


def parse_scu(text):
    """'0.25', '0,25', '1 496', '1,496' or '1.496' -> SCU as a number (whole amounts as int), None if it isn't one.
    A separator followed by groups of exactly three digits after a non-zero number is a thousands separator
    (1,496 = 1496); any other comma or point is a decimal mark (0,25 = 0.25, 1.5 = 1.5)."""
    s = str(text or "").strip().replace("\u00a0", "").replace(" ", "")
    if not s:
        return None
    if re.fullmatch(r"[1-9]\d{0,2}([,.]\d{3})+", s):
        s = re.sub(r"[,.]", "", s)
    s = s.replace(",", ".")
    if not re.fullmatch(r"\d+(\.\d+)?", s):
        return None
    return scu_value(float(s))


def scu_value(x):
    """Rounds an SCU amount to thousandths (boxes can be 1/8 SCU); whole amounts become int (4608.0 -> 4608)."""
    x = round(float(x or 0), 3)
    return int(x) if x == int(x) else x


def fmt_scu(n):
    """SCU amounts: 1496 -> '1,496', 0.25 -> '0.25' (en) / '0,25' (no, de, fr)."""
    n = scu_value(n)
    if isinstance(n, int):
        return fmt_number(n)
    whole = fmt_number(int(abs(n)))
    decimals = f"{abs(n):.3f}".split(".")[1].rstrip("0")
    dec = "." if t("_thousands_sep") == "," else ","
    return ("−" if n < 0 else "") + whole + dec + decimals


def fmt_time(ts, short=False):
    return dt.datetime.fromtimestamp(ts).strftime(t("_date_short" if short else "_date_time"))


def fmt_duration(seconds):
    total_minutes = int(seconds) // 60
    h, m = divmod(total_minutes, 60)
    return t("duration_hm", h=h, m=m) if h else t("duration_m", m=m)


def category_name(code):
    """Category code from the database -> display name. Unknown codes are shown as they are."""
    return t("cat_" + code) if ("cat_" + code) in _fallback else code


def locomotion_name(code):
    return t("loco_" + code) if code and ("loco_" + code) in _fallback else (code or "")


set_language(FALLBACK)
