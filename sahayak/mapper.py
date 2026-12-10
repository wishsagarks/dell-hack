"""Screen-to-concept mapping: known portal maps, self-healing, and proposals for unseen forms.

A portal map is data (YAML or an operator-approved learned map). For an unseen form the
mapper reads labels, names, placeholders, input types and option lists in English, Hindi
and Tamil, scores every ontology concept, and proposes bindings. Proposals are never acted
on until an operator approves them.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field as dfield
from pathlib import Path
from urllib.parse import urlparse

import yaml

from . import safety
from .config import DATA_DIR
from .ontology import Ontology

ABBREVIATIONS = {
    "dob": "date of birth", "mob": "mobile", "mobno": "mobile number", "phno": "phone number", "ph": "phone",
    "acno": "account number", "accno": "account number", "acc": "account", "acct": "account", "ac": "account",
    "addr": "address", "pincode": "pin code", "pin": "pin", "fname": "father name", "fathername": "father name",
    "fathersname": "father name", "appname": "applicant name", "applicantname": "applicant name",
    "uid": "aadhaar", "aadhar": "aadhaar", "aadhaarno": "aadhaar number", "ifsccode": "ifsc", "inc": "income",
    "annualincome": "annual income", "hof": "head of family", "dist": "district", "perc": "percentage",
    "pct": "percentage", "holder": "holder", "holdername": "holder name", "inst": "institution", "gen": "gender",
}
AUTOCOMPLETE = {
    "name": "person.name", "bday": "person.dob", "tel": "person.mobile", "tel-national": "person.mobile",
    "email": "person.email", "postal-code": "person.pin", "street-address": "person.address",
    "address-line1": "person.address", "sex": "person.gender", "address-level1": "person.state",
    "address-level2": "person.district",
}
SERVICE_HINTS = {
    "scholarship": ["scholarship", "छात्रवृत्ति", "உதவித்தொகை"],
    "old_age_pension": ["pension", "पेंशन", "ஓய்வூதியம்"],
    "ration_card": ["ration", "राशन", "குடும்ப அட்டை", "ரேஷன்"],
}
PROPOSE_THRESHOLD = 0.55


def norm(text: str) -> str:
    t = unicodedata.normalize("NFC", str(text or "")).lower()
    t = re.sub(r"[*:?()\[\]{}|/\\,_\-–—.]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def split_identifier(ident: str) -> str:
    """'appName' -> 'applicant name', 'acc_no' -> 'account no'."""
    if not ident:
        return ""
    s = re.sub(r"([a-z])([A-Z])", r"\1 \2", str(ident))
    s = re.sub(r"[\d_\-\.\[\]]+", " ", s).lower()
    words = []
    for w in s.split():
        words.append(ABBREVIATIONS.get(w, w))
    joined = "".join(s.split())
    if joined in ABBREVIATIONS:
        return ABBREVIATIONS[joined]
    return " ".join(words)


def _contains(hay: str, needle: str) -> bool:
    if not needle:
        return False
    return re.search(r"(?<![\w])" + re.escape(needle) + r"(?![\w])", hay) is not None


@dataclass
class Binding:
    key: str
    selector: str
    concept: str
    source: str  # map | healed | proposed | llm | guard
    confidence: float = 1.0
    slice: tuple[int, int] | None = None
    field: dict = dfield(default_factory=dict)
    alternatives: list[tuple[str, float]] = dfield(default_factory=list)

    def to_dict(self) -> dict:
        return {"key": self.key, "selector": self.selector, "concept": self.concept, "source": self.source,
                "confidence": round(self.confidence, 2), "slice": list(self.slice) if self.slice else None,
                "label": self.field.get("label") or self.field.get("placeholder") or self.field.get("name") or "",
                "alternatives": [{"concept": c, "confidence": round(s, 2)} for c, s in self.alternatives]}


@dataclass
class Screen:
    portal: str
    service: str
    id: str
    match: dict
    fields: list[dict]
    actions: list[dict]
    learned: bool = False


class Mapper:
    def __init__(self, onto: Ontology, portals_dir: Path = DATA_DIR / "portals"):
        self.onto = onto
        self.screens: list[Screen] = []
        for p in sorted(portals_dir.glob("*.yaml")):
            self.add_map(yaml.safe_load(p.read_text(encoding="utf-8")))
        self._synonyms = {
            cid: sorted({norm(s) for syns in c.synonyms.values() for s in syns} | {norm(l) for l in c.labels.values()},
                        key=len, reverse=True)
            for cid, c in onto.concepts.items()
        }

    def add_map(self, m: dict, learned: bool = False) -> None:
        for s in m["screens"]:
            for f in s.get("fields", []):
                if f["concept"] not in self.onto.concepts:
                    raise ValueError(f"portal {m['portal']} uses unknown concept {f['concept']}")
            # Replace an older learned version of the same screen.
            self.screens = [x for x in self.screens if not (x.portal == m["portal"] and x.id == s["id"])]
            self.screens.append(Screen(m["portal"], m.get("service", "unknown"), s["id"], s.get("match", {}),
                                       s.get("fields", []), s.get("actions", []), learned))

    # ------------------------------------------------------------ matching known screens
    @staticmethod
    def signature(snapshot: dict) -> list[str]:
        return sorted({f.get("key") or f.get("selector") for f in snapshot.get("fields", []) if f.get("visible", True)})

    def match(self, snapshot: dict) -> Screen | None:
        path = urlparse(snapshot.get("url", "")).path or "/"
        headings = [norm(h) for h in snapshot.get("headings", [])]
        sig = set(self.signature(snapshot))
        best = None
        for s in self.screens:
            m = s.match
            if "path" in m and m["path"] != path:
                continue
            if "path_contains" in m and m["path_contains"] not in path:
                continue
            if "heading_contains" in m and not any(norm(m["heading_contains"]) in h for h in headings):
                continue
            if "signature" in m:
                ref = set(m["signature"])
                if not ref or len(ref & sig) / len(ref | sig) < 0.6:
                    continue
            if not m:
                continue
            best = s  # later (learned) maps override earlier ones
        return best

    # ------------------------------------------------------------ resolving a known screen
    @staticmethod
    def _find(snapshot: dict, selector: str) -> dict | None:
        for f in snapshot.get("fields", []):
            if f.get("selector") == selector or f.get("key") == selector:
                return f
            if selector.startswith("#") and f.get("id") == selector[1:]:
                return f
            m = re.fullmatch(r'(?:input)?\[name=["\']?([^"\'\]]+)["\']?\]', selector)
            if m and f.get("name") == m.group(1):
                return f
        return None

    def resolve(self, screen: Screen, snapshot: dict) -> tuple[list[Binding], list[str]]:
        """Bind a known screen's fields. Missing selectors are healed by scoring, else reported."""
        bindings: list[Binding] = []
        missing: list[str] = []
        used: set[str] = set()
        for spec in screen.fields:
            f = self._find(snapshot, spec["selector"])
            if f is None:
                missing.append(spec["concept"])
                continue
            used.add(f["key"])
            bindings.append(Binding(f["key"], f["selector"], spec["concept"], "map", 1.0,
                                    tuple(spec["slice"]) if spec.get("slice") else None, f))
        # Self-heal: the page moved a field; find it by meaning among unbound fields.
        for cid in list(missing):
            cands = []
            for f in snapshot.get("fields", []):
                if f["key"] in used or safety.field_guard(f):
                    continue
                score = self.score_concepts(f).get(cid, 0)
                if score >= 0.6:
                    cands.append((score, f))
            if cands:
                score, f = max(cands, key=lambda x: x[0])
                used.add(f["key"])
                bindings.append(Binding(f["key"], f["selector"], cid, "healed", score, None, f))
                missing.remove(cid)
        # Defence in depth: person-only fields are added even if the map forgot them.
        for f in snapshot.get("fields", []):
            if f["key"] in used:
                continue
            g = safety.field_guard(f)
            if g and g != "skip":
                bindings.append(Binding(f["key"], f["selector"], g, "guard", 1.0, None, f))
        return self._dom_order(bindings, snapshot), missing

    @staticmethod
    def _dom_order(bindings: list[Binding], snapshot: dict) -> list[Binding]:
        order = {f["key"]: i for i, f in enumerate(snapshot.get("fields", []))}
        return sorted(bindings, key=lambda b: (order.get(b.key, 9999), b.slice[0] if b.slice else 0))

    # ------------------------------------------------------------ scoring for unseen forms
    def _score_text(self, text: str, weight: float) -> dict[str, float]:
        scores: dict[str, float] = {}
        if not text:
            return scores
        for cid, syns in self._synonyms.items():
            best = 0.0
            matched = ""
            for syn in syns:
                if not syn:
                    continue
                if text == syn:
                    best, matched = 1.0, syn
                    break
                if _contains(text, syn):
                    s = 0.55 + 0.4 * min(1.0, len(syn) / max(len(text), 1))
                    if s > best:
                        best, matched = s, syn
            if best:
                c = self.onto.concept(cid)
                if any(_contains(text, a) and not _contains(matched, a) for a in c.avoid):
                    best *= 0.25
                scores[cid] = best * weight
        return scores

    def score_concepts(self, f: dict) -> dict[str, float]:
        scores: dict[str, float] = {}

        def merge(d: dict[str, float]):
            for k, v in d.items():
                scores[k] = max(scores.get(k, 0), v)

        label = norm(f.get("label"))
        merge(self._score_text(label, 1.0))
        merge(self._score_text(norm(f.get("aria")), 0.95))
        merge(self._score_text(norm(f.get("placeholder")), 0.75))
        merge(self._score_text(norm(split_identifier(f.get("name") or "")), 0.8))
        merge(self._score_text(norm(split_identifier(f.get("id") or "")), 0.8))
        ac = (f.get("autocomplete") or "").lower().strip()
        if ac in AUTOCOMPLETE:
            merge({AUTOCOMPLETE[ac]: 0.95})
        ftype = (f.get("type") or "").lower()
        if ftype == "email":
            merge({"person.email": 0.9})
        for cid in list(scores):
            c = self.onto.concept(cid)
            if ftype == "date":
                scores[cid] = scores[cid] + 0.15 if c.type == "date" else scores[cid] - 0.2
            if ftype == "tel" and cid == "person.mobile":
                scores[cid] += 0.15
            ml = f.get("maxlength")
            if ml and ((ml == 12 and cid == "aadhaar.number") or (ml == 6 and cid == "person.pin")
                       or (ml == 10 and cid == "person.mobile") or (ml == 11 and cid == "bank.ifsc")):
                scores[cid] += 0.1
        options = f.get("options") or []
        if options:
            for cid, c in self.onto.concepts.items():
                if not c.enum:
                    continue
                texts = [o.get("text") or o.get("value") for o in options if (o.get("value") or o.get("text"))]
                texts = [t for t in texts if t and not re.fullmatch(r"[-\s]*(select|चुनें|choose|தேர்ந்தெடு)[^\w]*.*", str(t).lower())]
                if not texts:
                    continue
                hits = sum(1 for t in texts if self.onto.enum_match(c.enum, t))
                if hits / len(texts) >= 0.6:
                    scores[cid] = max(scores.get(cid, 0), 0.9)
        return {k: min(v, 1.0) for k, v in scores.items() if v > 0}

    def propose(self, snapshot: dict, llm=None) -> dict:
        """Propose bindings for an unseen form. Nothing here is acted on without approval."""
        bindings: list[Binding] = []
        unresolved: list[dict] = []
        for f in snapshot.get("fields", []):
            g = safety.field_guard(f)
            if g == "skip":
                continue
            if g:
                bindings.append(Binding(f["key"], f["selector"], g, "guard", 1.0, None, f))
                continue
            scores = self.score_concepts(f)
            ranked = sorted(((c, s) for c, s in scores.items()
                             if self.onto.concept(c).handling in ("agent", "sensitive")), key=lambda x: -x[1])
            if ranked and ranked[0][1] >= PROPOSE_THRESHOLD:
                b = Binding(f["key"], f["selector"], ranked[0][0], "proposed", ranked[0][1], None, f, ranked[1:4])
                bindings.append(b)
            else:
                unresolved.append({"key": f["key"], "selector": f["selector"],
                                   "label": f.get("label") or f.get("placeholder") or f.get("name") or "",
                                   "alternatives": [{"concept": c, "confidence": round(s, 2)} for c, s in ranked[:3]]})
        if llm is not None and unresolved:
            for u in list(unresolved):
                cid = llm.suggest_concept(u["label"], [c for c, x in self.onto.concepts.items() if x.handling in ("agent", "sensitive")])
                if cid:
                    f = next(x for x in snapshot["fields"] if x["key"] == u["key"])
                    bindings.append(Binding(f["key"], f["selector"], cid, "llm", 0.6, None, f))
                    unresolved.remove(u)
        self._detect_split_fields(bindings)
        buttons = []
        for b in snapshot.get("buttons", []):
            if not b.get("visible", True):
                continue
            kind, risk = safety.classify_button(b)
            buttons.append({"selector": b["selector"], "text": b.get("text", ""), "kind": kind, "risk": risk})
        return {
            "fields": [b.to_dict() for b in self._dom_order(bindings, snapshot)],
            "unresolved": unresolved,
            "buttons": buttons,
            "service": self.guess_service(snapshot),
        }

    def _detect_split_fields(self, bindings: list[Binding]) -> None:
        """Aadhaar typed into three 4-digit boxes: give each box its slice."""
        groups: dict[str, list[Binding]] = {}
        for b in bindings:
            groups.setdefault(b.concept, []).append(b)
        for cid, bs in groups.items():
            if len(bs) < 2:
                continue
            lengths = [b.field.get("maxlength") for b in bs]
            if all(isinstance(x, int) and x > 0 for x in lengths) and cid == "aadhaar.number" and sum(lengths) == 12:
                start = 0
                for b, ln in zip(bs, lengths):
                    b.slice = (start, start + ln)
                    start += ln

    @staticmethod
    def guess_service(snapshot: dict) -> str:
        text = norm(" ".join([snapshot.get("title", "")] + snapshot.get("headings", [])))
        for sid, words in SERVICE_HINTS.items():
            if any(norm(w) in text for w in words):
                return sid
        return "unknown"

    def learned_map(self, snapshot: dict, approved_fields: list[dict], buttons: list[dict], service: str) -> dict:
        """Turn an approved proposal into a portal map that is reused for everyone."""
        parsed = urlparse(snapshot.get("url", ""))
        portal = f"learned:{parsed.netloc}{parsed.path}"
        fields = []
        for f in approved_fields:
            if not f.get("concept") or f["concept"] not in self.onto.concepts:
                continue
            item = {"selector": f["selector"], "concept": f["concept"]}
            if f.get("slice"):
                item["slice"] = list(f["slice"])
            fields.append(item)
        actions = [{"selector": b["selector"], "kind": b["kind"], "risk": b["risk"]} for b in buttons if b.get("risk") != "unmapped"]
        return {
            "portal": portal,
            "service": service if service in self.onto.services else "unknown",
            "screens": [{"id": "main", "match": {"path": parsed.path or "/", "signature": self.signature(snapshot)},
                         "fields": fields, "actions": actions}],
        }
