"""Indian number skills: digit normalisation, ₹ formatting, spoken amounts, parsing.

"2 लाख 50 हज़ार" is how people say ₹2,50,000; Western "250 thousand" confuses them.
"""
from __future__ import annotations

import re

_DIGIT_MAP = {ord(c): str(i) for i, c in enumerate("०१२३४५६७८९")}
_DIGIT_MAP.update({ord(c): str(i) for i, c in enumerate("௦௧௨௩௪௫௬௭௮௯")})


def normalize_digits(text: str) -> str:
    """Convert Devanagari and Tamil digits to ASCII digits."""
    return text.translate(_DIGIT_MAP)


def format_inr(amount: int) -> str:
    """1234567 -> '₹12,34,567' (Indian digit grouping)."""
    negative = amount < 0
    s = str(abs(int(amount)))
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        head = re.sub(r"(\d)(?=(\d{2})+$)", r"\1,", head)
        s = f"{head},{tail}"
    return ("-₹" if negative else "₹") + s


_UNITS = {
    "en": {"crore": "crore", "lakh": "lakh", "thousand": "thousand", "rupees": "rupees"},
    "hi": {"crore": "करोड़", "lakh": "लाख", "thousand": "हज़ार", "rupees": "रुपये"},
    "ta": {"crore": "கோடி", "lakh": "லட்சம்", "thousand": "ஆயிரம்", "rupees": "ரூபாய்"},
}


def speak_amount(amount: int, lang: str = "en") -> str:
    """250000 -> '2 lakh 50 thousand rupees' / '2 लाख 50 हज़ार रुपये'."""
    u = _UNITS.get(lang, _UNITS["en"])
    amount = int(round(amount))
    if amount == 0:
        return f"0 {u['rupees']}"
    parts = []
    crore, rest = divmod(amount, 10_000_000)
    lakh, rest = divmod(rest, 100_000)
    thousand, rest = divmod(rest, 1000)
    if crore:
        parts.append(f"{crore} {u['crore']}")
    if lakh:
        parts.append(f"{lakh} {u['lakh']}")
    if thousand:
        parts.append(f"{thousand} {u['thousand']}")
    if rest:
        parts.append(str(rest))
    return " ".join(parts) + f" {u['rupees']}"


_MULTIPLIERS = {
    "crore": 10_000_000, "cr": 10_000_000, "करोड़": 10_000_000, "करोड": 10_000_000, "கோடி": 10_000_000,
    "lakh": 100_000, "lakhs": 100_000, "lac": 100_000, "lacs": 100_000, "laakh": 100_000, "lak": 100_000,
    "लाख": 100_000, "லட்சம்": 100_000, "இலட்சம்": 100_000,
    "thousand": 1000, "hazar": 1000, "hazaar": 1000, "hajar": 1000, "k": 1000,
    "हज़ार": 1000, "हजार": 1000, "ஆயிரம்": 1000,
    "hundred": 100, "sau": 100, "सौ": 100, "நூறு": 100,
}

# Fractional prefixes used in Hindi speech: ढाई लाख = 2.5 lakh.
_FRACTION_WORDS = {
    "dhai": 2.5, "ढाई": 2.5, "dedh": 1.5, "डेढ़": 1.5, "डेढ": 1.5,
}
_ADD_WORDS = {"sade": 0.5, "saade": 0.5, "साढ़े": 0.5, "साढे": 0.5, "sava": 0.25, "sawa": 0.25, "सवा": 0.25}
_SUB_WORDS = {"paune": -0.25, "पौने": -0.25}

_SMALL_NUMBERS = {
    # English
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
    "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
    # Hindi (romanised and Devanagari)
    "ek": 1, "do": 2, "teen": 3, "char": 4, "chaar": 4, "paanch": 5, "panch": 5, "chhah": 6, "chhe": 6,
    "saat": 7, "aath": 8, "nau": 9, "das": 10, "gyarah": 11, "barah": 12,
    "एक": 1, "दो": 2, "तीन": 3, "चार": 4, "पांच": 5, "पाँच": 5, "छह": 6, "छः": 6, "सात": 7, "आठ": 8,
    "नौ": 9, "दस": 10, "ग्यारह": 11, "बारह": 12,
    # Tamil
    "ஒன்று": 1, "இரண்டு": 2, "மூன்று": 3, "நான்கு": 4, "ஐந்து": 5, "ஆறு": 6, "ஏழு": 7, "எட்டு": 8,
    "ஒன்பது": 9, "பத்து": 10,
}

_STRIP_WORDS = {"rs", "rs.", "inr", "rupees", "rupee", "rupaye", "रुपये", "रुपए", "रु", "रु.", "ரூபாய்", "ரூ", "only", "मात्र", "₹"}


def parse_amount(text: str) -> int | None:
    """Parse spoken or typed rupee amounts. Returns None if nothing usable.

    Handles: "250000", "2,50,000", "₹2.5 lakh", "2 lakh 50 thousand", "ढाई लाख",
    "साढ़े 3 लाख", "2 லட்சம் 50 ஆயிரம்", "do lakh".
    """
    if text is None:
        return None
    t = normalize_digits(str(text)).lower().replace("₹", " ")
    t = re.sub(r"(?<=\d),(?=\d)", "", t)  # Indian or Western digit grouping
    tokens = [tok for tok in re.split(r"[\s/-]+", t) if tok and tok not in _STRIP_WORDS]
    if not tokens:
        return None
    # Plain number
    if len(tokens) == 1 and re.fullmatch(r"\d+(\.\d+)?", tokens[0]):
        return int(round(float(tokens[0])))
    total = 0.0
    current: float | None = None
    adjust = 0.0
    seen_any = False
    for tok in tokens:
        tok = tok.strip(".,")
        m = re.fullmatch(r"(\d+(?:\.\d+)?)([a-z]+)?", tok)
        if m:
            current = float(m.group(1)) + adjust
            adjust = 0.0
            seen_any = True
            if m.group(2) and m.group(2) in _MULTIPLIERS:
                total += current * _MULTIPLIERS[m.group(2)]
                current = None
            continue
        if tok in _FRACTION_WORDS:
            current = _FRACTION_WORDS[tok]
            seen_any = True
            continue
        if tok in _ADD_WORDS:
            adjust = _ADD_WORDS[tok]
            continue
        if tok in _SUB_WORDS:
            adjust = _SUB_WORDS[tok]
            continue
        if tok in _SMALL_NUMBERS:
            current = _SMALL_NUMBERS[tok] + adjust
            adjust = 0.0
            seen_any = True
            continue
        if tok in _MULTIPLIERS:
            mult = _MULTIPLIERS[tok]
            total += (current if current is not None else 1) * mult
            current = None
            seen_any = True
            continue
        if tok in {"and", "aur", "और", "மற்றும்"}:
            continue
        return None  # unknown word: refuse to guess
    if current is not None:
        total += current
    if not seen_any:
        return None
    return int(round(total))


def parse_small_int(text: str) -> int | None:
    """Parse a small count such as household size: '5', 'paanch', 'ஐந்து'."""
    t = normalize_digits(str(text)).strip().lower()
    t = re.sub(r"\b(log|लोग|members?|people|persons?|सदस्य|பேர்|நபர்கள்)\b", " ", t).strip()
    if re.fullmatch(r"\d+", t):
        return int(t)
    return _SMALL_NUMBERS.get(t)
