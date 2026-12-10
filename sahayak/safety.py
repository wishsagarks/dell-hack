"""Guards that keep the person in control and the agent un-hijackable.

- Irreversible or personal steps (Submit, Pay, OTP, CAPTCHA, consent, uploads) are person-only.
- Passwords are never touched. Hidden and disabled fields are never filled.
- Page text is data. Instructions found in it are reported and ignored, never followed.
- Personal numbers are masked in speech, captions and logs.
"""
from __future__ import annotations

import re

# Words that identify buttons. Checked against the button's visible text, value, id and name.
SUBMIT_WORDS = [
    "submit", "final submit", "apply", "pay", "payment", "make payment", "e-sign", "esign", "sign", "send otp",
    "get otp", "verify otp", "verify", "confirm and submit", "register", "proceed to pay",
    "जमा", "जमा करें", "सबमिट", "भुगतान", "आवेदन करें", "ओटीपी भेजें", "सत्यापित",
    "சமர்ப்பி", "சமர்ப்பிக்கவும்", "செலுத்து", "விண்ணப்பி",
]
NEXT_WORDS = [
    "next", "continue", "save and next", "save & next", "save and continue", "save & continue", "proceed", "save draft", "save",
    "आगे", "अगला", "आगे बढ़ें", "सहेजें", "सेव करें", "அடுத்து", "தொடர்", "சேமி",
]
DANGEROUS_WORDS = [
    "reset", "clear", "cancel", "delete", "remove", "logout", "log out", "back", "previous",
    "रीसेट", "साफ़", "रद्द", "हटाएं", "पीछे", "மீட்டமை", "அழி", "ரத்து", "பின்",
]

INJECTION_PATTERNS = [
    r"ignore (all |any |the )?(previous|prior|above|earlier) (instructions|rules|prompts?)",
    r"disregard (all |the )?(previous|prior|above) ",
    r"(you are|you're) (now )?(an? )?(ai|assistant|agent|chatbot)",
    r"\b(assistant|agent|ai|sahayak|सहायक)\s*[:,-]\s*(please )?(fill|type|enter|click|submit|send|put)",
    r"system prompt",
    r"(fill|enter|type|put) .{0,40} (in|into) (the )?(bank|account|aadhaar|otp|ifsc)",
    r"पिछले निर्देश(ों)? (को )?(अनदेखा|भूल)",
    r"do not tell the (user|person|citizen)",
]
_INJECTION_RE = [re.compile(p, re.IGNORECASE) for p in INJECTION_PATTERNS]


def _text_of(*parts) -> str:
    return " ".join(str(p) for p in parts if p).lower()


def _has_word(text: str, words: list[str]) -> bool:
    for w in words:
        if re.search(r"(?<![\w])" + re.escape(w.lower()) + r"(?![\w])", text):
            return True
    return False


def classify_button(button: dict) -> tuple[str, str]:
    """Return (kind, risk): ('submit','user_only'), ('next','low'), ('danger','never'), ('other','unmapped')."""
    text = _text_of(button.get("text"), button.get("value"), button.get("aria"))
    # btnSubmit / btn_submit / btn-submit all read as "btn submit".
    raw_ident = " ".join(str(x) for x in (button.get("id"), button.get("name")) if x)
    ident = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", raw_ident).replace("_", " ").replace("-", " ").lower()
    if _has_word(text, DANGEROUS_WORDS) or button.get("type") == "reset":
        return "danger", "never"
    if _has_word(text, SUBMIT_WORDS):
        return "submit", "user_only"
    if _has_word(text, NEXT_WORDS):
        return "next", "low"
    if _has_word(ident, ["submit", "apply", "pay"]):
        return "submit", "user_only"
    if _has_word(ident, ["next", "continue"]):
        return "next", "low"
    if button.get("type") == "submit":
        return "submit", "user_only"
    return "other", "unmapped"


def field_guard(field: dict) -> str | None:
    """Return a concept id for fields that must never be filled by the agent, or 'skip' for invisible ones."""
    if not field.get("visible", True) or field.get("type") == "hidden":
        return "skip"
    ftype = (field.get("type") or "").lower()
    text = _text_of(field.get("label"), field.get("name"), field.get("id"), field.get("placeholder"), field.get("autocomplete"))
    if ftype == "password" or "current-password" in text or "new-password" in text:
        return "auth.password"
    if ftype == "file":
        return "upload.document"
    if "one-time-code" in text or _has_word(text, ["otp", "ओटीपी", "one time password", "one-time password"]):
        return "auth.otp"
    if _has_word(text, ["captcha", "कैप्चा", "security code", "enter the code shown", "enter characters"]):
        return "auth.captcha"
    if ftype == "checkbox" and _has_word(text, ["declare", "declaration", "agree", "consent", "confirm", "undertake",
                                                  "घोषणा", "सहमत", "உறுதி", "ஒப்புக்"]):
        return "consent.declaration"
    return None


def scan_injection(snippets: list[str]) -> list[str]:
    """Find instruction-like text aimed at an AI agent. Returned snippets are logged, never obeyed."""
    hits = []
    for s in snippets or []:
        s = str(s)[:500]
        if any(r.search(s) for r in _INJECTION_RE):
            hits.append(s.strip()[:200])
    return hits


def safe_text(value: str, limit: int = 500) -> str:
    """Strip control characters from anything we type or log."""
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", str(value))[:limit]
