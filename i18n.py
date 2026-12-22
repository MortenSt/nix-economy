"""Language support for N.I.X Economy.

All visible text lives in lang/<code>.json. To add a language, copy lang/en.json to e.g. lang/es.json,
translate the values (keep the keys and the {placeholders}), and pick it in the language menu.
Missing keys fall back to English.
"""
import datetime as dt
import json
import os

APP_DIR = os.path.dirname(os.path.abspath(__file__))
LANG_DIR = os.path.join(APP_DIR, "lang")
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
