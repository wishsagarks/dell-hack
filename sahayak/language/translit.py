"""Name transliteration and spelling comparison.

The most common reason applications bounce is a name spelled differently from the
Aadhaar. When a person says their name in Hindi or Tamil, we transliterate it to
Roman script and compare it phonetically with the names on their documents, so the
form uses the Aadhaar spelling.
"""
from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher

# ---------------------------------------------------------------- Devanagari
_DEV_VOWELS = {
    "अ": "a", "आ": "aa", "इ": "i", "ई": "ee", "उ": "u", "ऊ": "oo", "ऋ": "ri",
    "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au", "ऑ": "o", "ऍ": "e",
}
_DEV_MATRAS = {
    "ा": "aa", "ि": "i", "ी": "ee", "ु": "u", "ू": "oo", "ृ": "ri",
    "े": "e", "ै": "ai", "ो": "o", "ौ": "au", "ॉ": "o", "ॅ": "e",
}
_DEV_CONS = {
    "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "n",
    "च": "ch", "छ": "chh", "ज": "j", "झ": "jh", "ञ": "n",
    "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n",
    "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n",
    "प": "p", "फ": "ph", "ब": "b", "भ": "bh", "म": "m",
    "य": "y", "र": "r", "ल": "l", "व": "v", "श": "sh", "ष": "sh", "स": "s", "ह": "h",
    "ळ": "l",
}
_DEV_NUKTA = {"क": "q", "ख": "kh", "ग": "g", "ज": "z", "ड": "r", "ढ": "rh", "फ": "f", "य": "y"}
_VIRAMA = "्"
_NUKTA = "़"
_ANUSVARA = "ं"
_CHANDRABINDU = "ँ"
_VISARGA = "ः"


def _dev_word(word: str) -> str:
    """Transliterate one Devanagari word with simple schwa deletion."""
    # Units: list of (consonant_roman | None, vowel_roman, is_inherent)
    units: list[list] = []
    i = 0
    chars = list(word)
    while i < len(chars):
        c = chars[i]
        if c in _DEV_CONS:
            roman = _DEV_CONS[c]
            if i + 1 < len(chars) and chars[i + 1] == _NUKTA:
                roman = _DEV_NUKTA.get(c, roman)
                i += 1
            nxt = chars[i + 1] if i + 1 < len(chars) else ""
            if nxt == _VIRAMA:
                units.append([roman, "", False])
                i += 2
                continue
            if nxt in _DEV_MATRAS:
                units.append([roman, _DEV_MATRAS[nxt], False])
                i += 2
                continue
            units.append([roman, "a", True])
            i += 1
            continue
        if c in _DEV_VOWELS:
            units.append([None, _DEV_VOWELS[c], False])
            i += 1
            continue
        if c in (_ANUSVARA, _CHANDRABINDU):
            nxt_cons = chars[i + 1] if i + 1 < len(chars) else ""
            nasal = "m" if _DEV_CONS.get(nxt_cons, "")[:1] in ("p", "b", "m") else "n"
            units.append([nasal, "", False])
            i += 1
            continue
        if c == _VISARGA:
            units.append(["h", "", False])
            i += 1
            continue
        units.append([c, "", False])
        i += 1

    # Schwa deletion: drop a word-final inherent 'a' (राम -> ram), and an inherent
    # 'a' in the pattern C a C V when it is not in the first syllable (कमला -> kamla).
    n = len(units)
    for idx in range(n):
        cons, vowel, inherent = units[idx]
        if not inherent:
            continue
        if idx == n - 1 and n > 1:
            prev_cons, prev_vowel, _ = units[idx - 1]
            if prev_cons is not None and prev_vowel == "" and prev_cons not in ("n", "m", "h"):
                continue  # conjunct before final schwa keeps it: राजेंद्र -> rajendra
            units[idx][1] = ""
            continue
        if idx == 0:
            continue
        if idx + 1 < n:
            nxt_cons, nxt_vowel, nxt_inherent = units[idx + 1]
            prev_has_vowel = bool(units[idx - 1][1])
            next_is_cv = nxt_cons is not None and nxt_vowel and not (idx + 1 == n - 1 and nxt_inherent)
            if prev_has_vowel and next_is_cv:
                units[idx][1] = ""
    return "".join((c or "") + v for c, v, _ in units)


# ---------------------------------------------------------------- Tamil
_TA_VOWELS = {
    "அ": "a", "ஆ": "aa", "இ": "i", "ஈ": "ee", "உ": "u", "ஊ": "oo",
    "எ": "e", "ஏ": "e", "ஐ": "ai", "ஒ": "o", "ஓ": "o", "ஔ": "au",
}
_TA_SIGNS = {
    "ா": "aa", "ி": "i", "ீ": "ee", "ு": "u", "ூ": "oo",
    "ெ": "e", "ே": "e", "ை": "ai", "ொ": "o", "ோ": "o", "ௌ": "au",
}
_TA_CONS = {
    "க": "k", "ங": "ng", "ச": "ch", "ஞ": "nj", "ட": "t", "ண": "n", "த": "th", "ந": "n",
    "ப": "p", "ம": "m", "ய": "y", "ர": "r", "ல": "l", "வ": "v", "ழ": "zh", "ள": "l",
    "ற": "r", "ன": "n", "ஜ": "j", "ஷ": "sh", "ஸ": "s", "ஹ": "h",
}
_PULLI = "்"


_TA_VOICED = {"k": "g", "t": "d", "th": "d", "ch": "s"}
_TA_NASALS = ("ng", "nj", "n", "m")


def _ta_word(word: str) -> str:
    out: list[str] = []
    chars = list(word)
    i = 0

    def voiced(roman: str) -> str:
        # Tamil writes one letter for k/g, t/d, ch/s: between vowels or after a nasal it is voiced.
        if not out or roman not in _TA_VOICED:
            return roman
        prev = out[-1]
        if prev[-1:] in "aeiou" or prev in _TA_NASALS:
            return _TA_VOICED[roman]
        return roman

    while i < len(chars):
        c = chars[i]
        if c in _TA_CONS:
            roman = _TA_CONS[c]
            nxt = chars[i + 1] if i + 1 < len(chars) else ""
            if nxt == _PULLI:
                out.append(roman)
                i += 2
                continue
            roman = voiced(roman)
            if nxt in _TA_SIGNS:
                out.append(roman + _TA_SIGNS[nxt])
                i += 2
                continue
            out.append(roman + "a")
            i += 1
            continue
        if c in _TA_VOWELS:
            out.append(_TA_VOWELS[c])
            i += 1
            continue
        out.append(c)
        i += 1
    s = "".join(out)
    # Sanskrit-derived clusters commonly romanised differently: ட்ச -> ksh (லட்சுமி -> Lakshmi)
    s = s.replace("tsu", "ksh").replace("tchu", "ksh").replace("tch", "ksh").replace("ts", "ksh")
    if s.startswith("ch"):
        s = "s" + s[2:]           # சுந்தரம் -> sundaram
    s = re.sub(r"nd?th(?=[aeiou])", "nd", s)  # ந்த before a vowel -> nd (Sundaram); final -nth stays (Vasanth)
    s = s.replace("ngg", "ng")
    return s


# ---------------------------------------------------------------- public API
def script_of(text: str) -> str:
    """'deva', 'taml', 'latn' or 'other' by majority of letters."""
    counts = {"deva": 0, "taml": 0, "latn": 0}
    for ch in text:
        cp = ord(ch)
        if 0x0900 <= cp <= 0x097F:
            counts["deva"] += 1
        elif 0x0B80 <= cp <= 0x0BFF:
            counts["taml"] += 1
        elif ch.isascii() and ch.isalpha():
            counts["latn"] += 1
    best = max(counts, key=counts.get)
    return best if counts[best] else "other"


def _name_style(roman: str) -> str:
    """Make a raw transliteration look like an Indian name in Roman script."""
    s = roman
    s = re.sub(r"aa", "a", s)
    s = re.sub(r"ee\b", "i", s)  # final long i: kumaree -> kumari
    s = re.sub(r"oo\b", "u", s)
    return s


def to_roman(text: str) -> str:
    """Transliterate Devanagari or Tamil text to a Roman-script name. Latin passes through."""
    text = unicodedata.normalize("NFC", text.strip())
    words = re.split(r"\s+", text)
    out = []
    for w in words:
        if not w:
            continue
        sc = script_of(w)
        if sc == "deva":
            r = _dev_word(w)
        elif sc == "taml":
            r = _ta_word(w)
        else:
            r = w
        r = _name_style(r) if sc in ("deva", "taml") else r
        out.append(r[:1].upper() + r[1:] if sc in ("deva", "taml") else r)
    return " ".join(out)


def phonetic_key(name: str) -> str:
    """A rough phonetic key so 'Suneeta' ~ 'Sunita' and 'Latchumi' ~ 'Lakshmi'."""
    s = to_roman(name).lower()
    s = re.sub(r"[^a-z]", "", s)
    for a, b in [
        ("ksh", "x"), ("tch", "x"), ("chh", "c"), ("aa", "a"), ("ee", "i"), ("ii", "i"),
        ("oo", "u"), ("ou", "u"), ("w", "v"), ("ph", "f"), ("sh", "s"), ("zh", "l"),
        ("th", "t"), ("dh", "d"), ("bh", "b"), ("kh", "k"), ("gh", "g"), ("jh", "j"),
        ("ch", "c"), ("ck", "k"), ("q", "k"), ("z", "j"),
        ("g", "k"), ("d", "t"), ("b", "p"),
    ]:
        s = s.replace(a, b)
    s = s.replace("h", "")
    s = re.sub(r"(.)\1+", r"\1", s)
    if len(s) > 3 and s.endswith("a"):
        s = s[:-1]
    return s


def similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, phonetic_key(a), phonetic_key(b)).ratio()


_HONORIFICS = {"shri", "sri", "smt", "smt.", "shrimati", "mr", "mr.", "mrs", "mrs.", "ms", "ms.", "km", "km.", "dr", "dr."}


def _tokens(name: str) -> list[str]:
    t = re.sub(r"[.\-']", " ", name.lower())
    return [w for w in t.split() if w and w not in _HONORIFICS]


def name_match(reference: str, other: str) -> str:
    """Compare a name with the reference (Aadhaar) name.

    Returns one of:
      'exact'     identical
      'format'    same letters; only case, spacing, dots or honorifics differ
      'initials'  other uses initials for some parts ('Ramesh P Yadav')
      'spelling'  sounds the same but is spelled differently ('Suneeta' vs 'Sunita')
      'different' a different name
    """
    if reference == other:
        return "exact"
    ra, ob = _tokens(reference), _tokens(other)
    if ra == ob:
        return "format"
    if not ra or not ob:
        return "different"
    # Initials: same number of parts or fewer, every part either equal or an initial.
    if len(ob) == len(ra) and any(len(t) == 1 for t in ob):
        if all(o == r or (len(o) == 1 and r.startswith(o)) for o, r in zip(ob, ra)):
            return "initials"
    if len(ob) == len(ra) and all(o == r or similarity(o, r) >= 0.8 for o, r in zip(ob, ra)):
        return "spelling"
    if similarity(" ".join(ra), " ".join(ob)) >= 0.88:
        return "spelling"
    return "different"
