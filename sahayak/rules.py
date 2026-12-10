"""Fixed rules: formats, eligibility, document freshness and cross-document consistency.

Facts come from here, never from a language model. Every failed rule becomes a Flag
with a message the agent can say in the person's language.
"""
from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field
from typing import Any

from .language.numbers import normalize_digits, parse_amount, parse_small_int, speak_amount, format_inr
from .language.translit import name_match, script_of, to_roman
from .ontology import Ontology

# ------------------------------------------------------------------ Verhoeff (Aadhaar check digit)
_D = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 2, 3, 4, 0, 6, 7, 8, 9, 5], [2, 3, 4, 0, 1, 7, 8, 9, 5, 6],
    [3, 4, 0, 1, 2, 8, 9, 5, 6, 7], [4, 0, 1, 2, 3, 9, 5, 6, 7, 8], [5, 9, 8, 7, 6, 0, 4, 3, 2, 1],
    [6, 5, 9, 8, 7, 1, 0, 4, 3, 2], [7, 6, 5, 9, 8, 2, 1, 0, 4, 3], [8, 7, 6, 5, 9, 3, 2, 1, 0, 4],
    [9, 8, 7, 6, 5, 4, 3, 2, 1, 0],
]
_P = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 5, 7, 6, 2, 8, 3, 0, 9, 4], [5, 8, 0, 3, 7, 9, 6, 1, 4, 2],
    [8, 9, 1, 6, 0, 4, 3, 5, 2, 7], [9, 4, 5, 3, 1, 2, 6, 8, 7, 0], [4, 2, 8, 6, 5, 7, 3, 9, 0, 1],
    [2, 7, 9, 3, 8, 0, 6, 4, 1, 5], [7, 0, 4, 6, 9, 1, 3, 2, 5, 8],
]
_INV = [0, 4, 3, 2, 1, 5, 6, 7, 8, 9]


def verhoeff_valid(num: str) -> bool:
    c = 0
    for i, ch in enumerate(reversed(num)):
        c = _D[c][_P[i % 8][int(ch)]]
    return c == 0


def verhoeff_digit(num: str) -> str:
    c = 0
    for i, ch in enumerate(reversed(num)):
        c = _D[c][_P[(i + 1) % 8][int(ch)]]
    return str(_INV[c])


# ------------------------------------------------------------------ flags
@dataclass
class Flag:
    id: str
    severity: str  # error | warning | info
    key: str       # phrase id
    params: dict = field(default_factory=dict)
    concept: str | None = None

    def render(self, onto: Ontology, lang: str) -> str:
        p = {}
        money = self.concept and onto.concepts.get(self.concept) and onto.concept(self.concept).type == "money"
        for k, v in self.params.items():
            if k.startswith("doc"):
                p[k] = onto.doc_label(v, lang)
            elif k == "label":
                p[k] = onto.label(v, lang) if v in onto.concepts else v
            elif k in ("value", "limit") and money:
                p[k] = speak_amount(int(v), lang)
            else:
                p[k] = v
        return onto.phrase(self.key, lang, **p)

    def to_dict(self, onto: Ontology, lang: str) -> dict:
        return {"id": self.id, "severity": self.severity, "concept": self.concept, "text": self.render(onto, lang)}


# ------------------------------------------------------------------ dates
_MONTHS = {m.lower(): i for i, m in enumerate(
    ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], start=1)}
MONTH_NAMES = {
    "en": ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"],
    "hi": ["जनवरी", "फ़रवरी", "मार्च", "अप्रैल", "मई", "जून", "जुलाई", "अगस्त", "सितंबर", "अक्टूबर", "नवंबर", "दिसंबर"],
    "ta": ["ஜனவரி", "பிப்ரவரி", "மார்ச்", "ஏப்ரல்", "மே", "ஜூன்", "ஜூலை", "ஆகஸ்ட்", "செப்டம்பர்", "அக்டோபர்", "நவம்பர்", "டிசம்பர்"],
}
_MONTH_WORDS = {name.lower(): i + 1 for names in MONTH_NAMES.values() for i, name in enumerate(names)}


def parse_date(text: str) -> dt.date | None:
    """Indian order first: 15/08/1990, 15-08-1990, 15 08 1990, 1990-08-15, 15 Aug 1990, 15 अगस्त 1990."""
    if isinstance(text, dt.date):
        return text
    t = normalize_digits(str(text)).strip().lower().replace(",", " ")
    t = re.sub(r"\s+", " ", t)
    try:
        if m := re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", t):
            return dt.date(int(m[1]), int(m[2]), int(m[3]))
        if m := re.fullmatch(r"(\d{1,2})[/\-. ](\d{1,2})[/\-. ](\d{4})", t):
            return dt.date(int(m[3]), int(m[2]), int(m[1]))
        if m := re.fullmatch(r"(\d{1,2}) ([^\d\s]+) (\d{4})", t):
            mon = _MONTH_WORDS.get(m[2]) or _MONTHS.get(m[2][:3])
            if mon:
                return dt.date(int(m[3]), mon, int(m[1]))
    except ValueError:
        return None
    return None


def age_on(dob: dt.date, today: dt.date) -> int:
    return today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))


def add_months(d: dt.date, months: int) -> dt.date:
    """Calendar months; 31 Jan + 1 month = 28/29 Feb."""
    y, m = divmod(d.month - 1 + months, 12)
    year, month = d.year + y, m + 1
    last = (dt.date(year + (month == 12), month % 12 + 1, 1) - dt.timedelta(days=1)).day
    return dt.date(year, month, min(d.day, last))


def months_between(earlier: dt.date, later: dt.date) -> int:
    m = (later.year - earlier.year) * 12 + (later.month - earlier.month)
    if later.day < earlier.day:
        m -= 1
    return m


# ------------------------------------------------------------------ normalisation per format
_NAME_RE = re.compile(r"[A-Za-z][A-Za-z .'\-]*")
_PAN_RE = re.compile(r"[A-Z]{5}[0-9]{4}[A-Z]")
_IFSC_RE = re.compile(r"[A-Z]{4}0[A-Z0-9]{6}")
_EMAIL_RE = re.compile(r"[^@\s]+@[^@\s]+\.[A-Za-z]{2,}")


def normalize(cid: str, raw: Any, onto: Ontology, today: dt.date) -> tuple[Any, str | None, dict]:
    """Return (normalised value, error phrase id or None, error params)."""
    c = onto.concept(cid)
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return None, "invalid_text", {}
    s = normalize_digits(str(raw)).strip()
    fmt = c.format

    if c.type == "enum":
        key = onto.enum_match(c.enum, s)
        return (key, None, {}) if key else (None, "invalid_option", {})
    if fmt == "name":
        if script_of(s) in ("deva", "taml"):
            s = to_roman(s)
        s = re.sub(r"\s+", " ", s).strip()
        return (s, None, {}) if _NAME_RE.fullmatch(s) else (None, "invalid_name", {})
    if fmt == "past_date":
        d = parse_date(s)
        if not d:
            return None, "invalid_date", {}
        if d > today:
            return None, "future_date", {}
        if today.year - d.year > 120:
            return None, "implausible_date", {}
        return d, None, {}
    if fmt == "mobile":
        digits = re.sub(r"[\s\-()]", "", s)
        digits = re.sub(r"^(\+91|0091|91(?=\d{10}$)|0(?=\d{10}$))", "", digits)
        return (digits, None, {}) if re.fullmatch(r"[6-9]\d{9}", digits) else (None, "invalid_mobile", {})
    if fmt == "aadhaar":
        digits = re.sub(r"[\s\-]", "", s)
        if not re.fullmatch(r"[2-9]\d{11}", digits) or not verhoeff_valid(digits):
            return None, "invalid_aadhaar", {}
        return digits, None, {}
    if fmt == "pan":
        v = re.sub(r"\s", "", s).upper()
        return (v, None, {}) if _PAN_RE.fullmatch(v) else (None, "invalid_pan", {})
    if fmt == "ifsc":
        v = re.sub(r"\s", "", s).upper()
        return (v, None, {}) if _IFSC_RE.fullmatch(v) else (None, "invalid_ifsc", {})
    if fmt == "pin":
        v = re.sub(r"\s", "", s)
        return (v, None, {}) if re.fullmatch(r"[1-9]\d{5}", v) else (None, "invalid_pin", {})
    if fmt == "account_number":
        v = re.sub(r"[\s\-]", "", s)
        return (v, None, {}) if re.fullmatch(r"\d{9,18}", v) else (None, "invalid_account", {})
    if fmt == "amount":
        v = parse_amount(s)
        return (v, None, {}) if v is not None and 0 <= v <= 1_000_000_000 else (None, "invalid_amount", {})
    if fmt == "percentage":
        try:
            v = float(s.replace("%", "").strip())
        except ValueError:
            return None, "invalid_percentage", {}
        if not 0 <= v <= 100:
            return None, "invalid_percentage", {}
        return (int(v) if v == int(v) else round(v, 2)), None, {}
    if fmt == "household_size":
        v = parse_small_int(s)
        return (v, None, {}) if v is not None and 1 <= v <= 30 else (None, "invalid_household", {})
    if fmt == "email":
        return (s, None, {}) if _EMAIL_RE.fullmatch(s) else (None, "invalid_email", {})
    # address, place, free_text
    s = re.sub(r"\s+", " ", s)
    if len(s) > 300:
        return None, "too_long", {"max": 300}
    return s, None, {}


# ------------------------------------------------------------------ display & fill formatting
def mask_digits(v: str, keep: int = 4) -> str:
    v = str(v)
    masked = "X" * max(0, len(v) - keep) + v[-keep:]
    if len(v) == 12:  # Aadhaar style grouping
        return f"{masked[:4]} {masked[4:8]} {masked[8:]}"
    return masked


def display(cid: str, value: Any, onto: Ontology, lang: str, speech: bool = False) -> str:
    """How a value is shown in captions (masked) or spoken (masked, local formats)."""
    if value is None:
        return ""
    c = onto.concept(cid)
    lang = onto.lang(lang)
    if c.handling == "sensitive":
        last4 = str(value)[-4:]
        if speech:
            key = "masked_account" if cid == "bank.account_number" else "masked_aadhaar"
            return onto.phrase(key, lang, last4=" ".join(last4))
        return mask_digits(str(value))
    if c.type == "date":
        d = value if isinstance(value, dt.date) else parse_date(value)
        if d:
            return f"{d.day} {MONTH_NAMES[lang][d.month - 1]} {d.year}"
    if c.type == "money":
        return speak_amount(int(value), lang) if speech else format_inr(int(value))
    if c.type == "enum":
        return onto.enum_label(c.enum, value, lang)
    if c.format == "percentage":
        return f"{value}%"
    if c.format == "mobile" and speech:
        return " ".join(str(value))
    return str(value)


def date_format_for(field: dict) -> str:
    """Pick the date format a field expects from its type, placeholder or pattern."""
    if field.get("type") == "date":
        return "%Y-%m-%d"
    hint = " ".join(str(field.get(k) or "") for k in ("placeholder", "pattern", "label", "format")).lower()
    if "yyyy-mm-dd" in hint:
        return "%Y-%m-%d"
    if "mm/dd/yyyy" in hint:
        return "%m/%d/%Y"
    if "dd-mm-yyyy" in hint:
        return "%d-%m-%Y"
    if "dd.mm.yyyy" in hint:
        return "%d.%m.%Y"
    return "%d/%m/%Y"


def fill_text(cid: str, value: Any, field: dict, onto: Ontology) -> str:
    """The exact string to type into a field."""
    c = onto.concept(cid)
    if c.type == "date":
        d = value if isinstance(value, dt.date) else parse_date(value)
        return d.strftime(date_format_for(field)) if d else str(value)
    if c.type == "enum":
        return onto.enum_label(c.enum, value, "en")
    if c.type == "money":
        return str(int(value))
    s = str(value)
    pattern = field.get("pattern") or ""
    if c.format == "name" and (pattern in ("[A-Z ]+", "[A-Z .]+", "^[A-Z ]+$") or field.get("uppercase")):
        s = s.upper()
    return s


def match_option(cid: str, value: Any, options: list[dict], onto: Ontology) -> dict | None:
    """Find the select/radio option for a value: by enum synonyms, then text, then fuzzy."""
    c = onto.concept(cid)
    if not options:
        return None
    if c.type == "enum":
        for o in options:
            for cand in (o.get("value"), o.get("text")):
                if not cand:
                    continue
                # Bilingual option text such as "बिहार / Bihar" or "Female (महिला)".
                parts = [cand] + [p for p in re.split(r"\s*[/|()]\s*", str(cand)) if p.strip()]
                if any(onto.enum_match(c.enum, p) == value for p in parts):
                    return o
        return None
    target = str(value).strip().lower()
    for o in options:
        if str(o.get("value", "")).strip().lower() == target or str(o.get("text", "")).strip().lower() == target:
            return o
    return None


def check_field(text: str, field: dict) -> tuple[str | None, dict]:
    """Constraints the page itself declares: maxlength and pattern."""
    maxlen = field.get("maxlength")
    if isinstance(maxlen, int) and maxlen > 0 and len(text) > maxlen:
        return "too_long", {"max": maxlen}
    pattern = field.get("pattern")
    if pattern:
        try:
            if not re.fullmatch(pattern, text):
                return "invalid_value_pattern", {}
        except re.error:
            pass
    return None, {}


# ------------------------------------------------------------------ service checks
_OPS = {
    "gte": lambda a, b: a >= b, "lte": lambda a, b: a <= b, "gt": lambda a, b: a > b,
    "lt": lambda a, b: a < b, "eq": lambda a, b: a == b,
}


def eligibility(service_id: str, profile, onto: Ontology, today: dt.date) -> list[Flag]:
    svc = onto.services.get(service_id) or onto.services["unknown"]
    flags: list[Flag] = []
    for rule in svc.get("eligibility", []):
        cid = rule["concept"]
        value = profile.age(today) if cid == "person.age" else profile.get(cid)
        concept_for_label = "person.dob" if cid == "person.age" else cid
        if value is None:
            flags.append(Flag(f"unknown:{rule['id']}", "warning", "rule_unknown", {"label": concept_for_label}, concept_for_label))
            continue
        if not _OPS[rule["op"]](value, rule["value"]):
            flags.append(Flag(f"ineligible:{rule['id']}", "error", rule["message"],
                              {"value": value, "limit": rule["value"]}, None if cid == "person.age" else cid))
    return flags


def document_checks(service_id: str, profile, onto: Ontology, today: dt.date) -> list[Flag]:
    svc = onto.services.get(service_id) or onto.services["unknown"]
    flags: list[Flag] = []
    for need in svc.get("documents", []):
        doc = profile.document(need["type"])
        if doc is None:
            flags.append(Flag(f"missing:{need['type']}", "error", "doc_missing", {"doc": need["type"]}))
            continue
        limit = need.get("max_age_months")
        if limit and doc.issued_on:
            issued = parse_date(doc.issued_on)
            if issued and today > add_months(issued, limit):
                months = months_between(issued, today)  # full months; spoken as "more than N months old"
                flags.append(Flag(f"expired:{need['type']}", "error", "cert_expired",
                                  {"doc": need["type"], "months": months, "limit": limit}))
    return flags


def consistency(profile, onto: Ontology) -> list[Flag]:
    """Names on every document must match the Aadhaar; documents must agree with each other."""
    flags: list[Flag] = []
    ref = profile.get("person.name")
    if ref:
        for doc in profile.documents:
            if doc.type == "aadhaar":
                continue
            printed = doc.printed_name()
            if not printed:
                continue
            kind = name_match(ref, printed)
            if kind in ("exact", "format"):
                continue
            key = {"initials": "name_initials", "spelling": "name_spelling"}.get(kind, "name_conflict")
            sev = "warning" if kind == "initials" else "error"
            flags.append(Flag(f"name:{doc.type}", sev, key, {"doc_b": doc.type, "a": ref, "b": printed}, "person.name"))
    for cid, facts in profile.all_facts.items():
        if len(facts) < 2 or cid in ("person.name",):
            continue
        first = facts[0]
        for other in facts[1:]:
            same = (name_match(str(first.value), str(other.value)) in ("exact", "format")) \
                if onto.concept(cid).format == "name" else first.value == other.value
            if not same:
                flags.append(Flag(f"conflict:{cid}:{other.doc_type}", "warning", "value_conflict",
                                  {"doc_a": first.doc_type, "doc_b": other.doc_type, "label": cid,
                                   "a": display(cid, first.value, onto, "en"), "b": display(cid, other.value, onto, "en")}, cid))
    return flags
