"""Understand short replies in English, Hindi, Tamil, Hinglish and Tanglish.

Deterministic on purpose: a yes/no that decides whether an Aadhaar number is typed
must never depend on a model's mood. An LLM can be added for long free text, but
commands and confirmations are matched here.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

YES = {
    "yes", "y", "yeah", "yep", "yup", "ok", "okay", "k", "sure", "correct", "right", "fine", "true",
    "haan", "han", "haa", "ha", "hanji", "haanji", "haji", "theek", "thik", "sahi", "bilkul", "accha", "achha", "acha",
    "हाँ", "हां", "हा", "हाँजी", "ठीक", "सही", "बिल्कुल", "बिलकुल", "अच्छा",
    "sari", "seri", "aamaa", "aama", "aam", "aamam", "ஆம்", "ஆமா", "ஆமாம்", "சரி",
}
YES_PHRASES = {
    "theek hai", "thik hai", "sahi hai", "ठीक है", "सही है", "हाँ जी", "जी हाँ", "ji haan", "haan ji",
    "bhar do", "भर दो", "भर दीजिए", "भर दें", "kar do", "कर दो", "go ahead", "fill it", "fill them", "do it",
    "நிரப்பு", "நிரப்புங்கள்", "sari thaan", "ஆமாம் சரி", "yes please", "that's right", "thats right",
}
NO = {
    "no", "n", "nope", "nah", "wrong", "incorrect", "false",
    "nahi", "nahin", "nai", "na", "galat", "mat",
    "नहीं", "नही", "ना", "गलत", "ग़लत", "मत",
    "illa", "illai", "illay", "vendam", "venam", "venaam",
    "இல்லை", "இல்ல", "தவறு", "வேண்டாம்",
}
FILLERS = {
    "hai", "है", "हैं", "please", "plz", "pls", "kripya", "कृपया", "ji", "जी", "thaan", "தான்", "to", "तो",
    "bhai", "sir", "madam", "mam", "ma'am", "its", "it's", "it", "is", "that", "this", "the", "ye", "yeh", "यह",
    "ah", "um", "hmm", "uh", "ங்க", "anna", "akka", "தயவுசெய்து", "but", "par", "पर", "lekin", "लेकिन",
}
REPEAT = {
    "repeat", "again", "say again", "once more", "pardon", "what", "sorry", "come again",
    "dobara", "phir se", "fir se", "firse", "phirse", "दोबारा", "फिर से", "एक बार और", "क्या", "kya",
    "மீண்டும்", "மறுபடி", "marupadi", "thirumba", "திரும்ப", "திரும்ப சொல்லுங்கள்", "enna", "என்ன",
}
EXPLAIN = {
    "explain", "what is this", "what does this mean", "meaning", "what is it", "i don't understand", "dont understand",
    "matlab", "kya hai", "ye kya hai", "yeh kya hai", "samjhao", "samjha do", "samajh nahi aaya",
    "मतलब", "क्या है", "यह क्या है", "ये क्या है", "समझाओ", "समझाइए", "समझ नहीं आया",
    "ithu enna", "இது என்ன", "புரியவில்லை", "புரியல", "puriyala", "puriyavillai", "vilakkunga", "விளக்குங்கள்",
}
SKIP = {
    "skip", "later", "leave it", "skip it", "next", "pass",
    "chhodo", "chhod do", "chodo", "chod do", "baad mein", "baad me", "छोड़ो", "छोड़ दो", "छोड़िए", "बाद में",
    "அடுத்து", "தவிர்", "விடு", "விடுங்கள்", "appuram", "அப்புறம்",
}
STOP = {
    "stop", "wait", "pause", "hold on", "cancel",
    "ruko", "roko", "band karo", "bas", "ruk jao", "रुको", "रोको", "बंद करो", "बस", "रुकिए", "रुक जाओ",
    "நிறுத்து", "நிறுத்துங்கள்", "நில்", "பொறு", "poru", "niruthu",
}
RESUME = {
    "continue", "resume", "go on", "carry on", "start", "start again", "proceed",
    "aage", "aage badho", "aage chalo", "chalo", "shuru karo", "आगे", "आगे बढ़ो", "आगे चलो", "चलो", "जारी रखो", "शुरू करो",
    "தொடரு", "தொடர்", "தொடருங்கள்", "thodaru", "thodarungal",
}
DONE = {
    "done", "finished", "did it", "i did it", "completed", "filled", "ho gaya", "ho gya", "hogaya", "kar diya", "bhar diya",
    "हो गया", "कर दिया", "भर दिया", "हो गई", "முடிந்தது", "முடிஞ்சது", "mudinjathu", "mudinthathu", "aachu", "ஆச்சு",
}
BACK = {"back", "go back", "previous", "peeche", "piche", "पीछे", "वापस", "பின்னால்", "pinnaal"}

LANG_WORDS = {
    "hi": {"hindi", "हिंदी", "हिन्दी", "இந்தி"},
    "ta": {"tamil", "தமிழ்", "तमिल", "thamizh"},
    "en": {"english", "अंग्रेज़ी", "अंग्रेजी", "इंग्लिश", "ஆங்கிலம்", "angrezi"},
}
LANG_CUES = {"mein", "me", "में", "bolo", "बोलो", "बोलिए", "speak", "switch", "in", "la", "ல", "pesu", "பேசு", "பேசுங்கள்", "talk", "language", "भाषा", "மொழி"}

VALUE_PREFIXES = [
    r"^my name is\s+", r"^name is\s+", r"^it is\s+", r"^it's\s+", r"^the number is\s+",
    r"^mera naam\s+", r"^naam\s+", r"^name\s+", r"^meri\s+", r"^mera\s+", r"^मेरा नाम\s+", r"^मेरा\s+", r"^मेरी\s+", r"^नाम\s+",
    r"^en peyar\s+", r"^என் பெயர்\s+", r"^என்\s+",
]
VALUE_SUFFIXES = [r"\s+hai$", r"\s+है$", r"\s+हैं$", r"\s+ஆகும்$", r"\s+தான்$", r"\s+thaan$"]


@dataclass
class Intent:
    kind: str  # yes|no|repeat|explain|skip|stop|resume|done|back|switch_lang|value|empty
    value: str | None = None
    lang: str | None = None


def normalize(text: str) -> str:
    t = unicodedata.normalize("NFC", text or "").strip().lower()
    t = t.replace("’", "'")
    t = re.sub(r"[!?।॥,;:\"“”()\[\]]+", " ", t)
    t = re.sub(r"\.(?=\s|$)", " ", t)
    return re.sub(r"\s+", " ", t).strip()


# Speech verbs around a command: "phir se bolo", "explain karo", "திரும்ப சொல்லுங்க". Stripped for command matching only.
COMMAND_VERBS = {"bolo", "boliye", "bataiye", "batao", "karo", "kariye", "बोलो", "बोलिए", "बताइए", "बताओ", "करो", "कीजिए",
                 "sollunga", "sollu", "சொல்லுங்கள்", "சொல்லுங்க", "சொல்லு", "please", "say", "tell", "me"}


def _strip_fillers(tokens: list[str]) -> list[str]:
    return [t for t in tokens if t not in FILLERS]


def clean_value(raw: str) -> str:
    """Remove 'my name is …', '… hai' from a spoken value, keeping the original case."""
    v = unicodedata.normalize("NFC", raw).strip().strip(".।")
    for p in VALUE_PREFIXES:
        v = re.sub(p, "", v, flags=re.IGNORECASE)
    for s in VALUE_SUFFIXES:
        v = re.sub(s, "", v, flags=re.IGNORECASE)
    return v.strip()


def parse(text: str) -> Intent:
    """Classify a reply. Command words win only when the whole reply is the command."""
    t = normalize(text)
    if not t:
        return Intent("empty")
    tokens = t.split()

    # Language switch: "hindi mein bolo", "switch to tamil", "தமிழ்".
    for lang, words in LANG_WORDS.items():
        if any(tok in words for tok in tokens):
            rest = [tok for tok in tokens if tok not in words and tok not in LANG_CUES and tok not in FILLERS and tok != "to"]
            if not rest:
                return Intent("switch_lang", lang=lang)

    if not _strip_fillers(tokens):
        return Intent("empty")  # "hmm", "uh", "ji": a sound, not an answer
    core = " ".join(_strip_fillers(tokens))
    bare = " ".join(tok for tok in _strip_fillers(tokens) if tok not in COMMAND_VERBS)
    commands = (("stop", STOP), ("resume", RESUME), ("done", DONE), ("explain", EXPLAIN), ("repeat", REPEAT),
                ("skip", SKIP), ("back", BACK), ("yes", YES_PHRASES))
    # The whole reply first ("ye kya hai" = explain), then the reply without filler words.
    for candidate in (t, core, bare):
        for kind, phrases in commands:
            if candidate in phrases:
                return Intent(kind)

    # No wins over yes ("theek nahi hai" = not okay). A no followed by content is a correction.
    no_idx = next((i for i, tok in enumerate(tokens) if tok in NO), None)
    if no_idx is not None:
        rest_tokens = [tok for i, tok in enumerate(tokens) if i != no_idx and tok not in NO]
        rest_tokens = _strip_fillers([tok for tok in rest_tokens if tok not in YES])
        if rest_tokens:
            # Recover original-case value after the no-word.
            original = re.split(r"\s+", unicodedata.normalize("NFC", text.strip()))
            kept = [w for w in original if normalize(w) not in NO and normalize(w) not in FILLERS]
            return Intent("no", value=clean_value(" ".join(kept)))
        return Intent("no")

    if all(tok in YES or tok in FILLERS for tok in tokens) and any(tok in YES for tok in tokens):
        return Intent("yes")

    # Leading yes followed by content: "haan, 2 lakh" -> a value.
    original = unicodedata.normalize("NFC", text.strip())
    first = normalize(original.split()[0]) if original.split() else ""
    if first in YES and len(tokens) > 1:
        original = original.split(None, 1)[1]
    return Intent("value", value=clean_value(original))
