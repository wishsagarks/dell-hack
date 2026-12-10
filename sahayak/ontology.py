"""Loads the citizen-services ontology, services and phrases, and renders text per language."""
from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml

from .config import DATA_DIR

SUPPORTED_LANGS = ("en", "hi", "ta")


class _SafeDict(dict):
    def __missing__(self, key):
        return "{" + key + "}"


@dataclass(frozen=True)
class Concept:
    id: str
    type: str
    handling: str
    format: str | None
    enum: str | None
    labels: dict
    explain: dict
    synonyms: dict
    avoid: tuple


class Ontology:
    def __init__(self, data_dir: Path = DATA_DIR):
        raw = yaml.safe_load((data_dir / "ontology.yaml").read_text(encoding="utf-8"))
        self.languages = raw["languages"]
        self.concepts: dict[str, Concept] = {}
        for cid, c in raw["concepts"].items():
            self.concepts[cid] = Concept(
                id=cid, type=c["type"], handling=c.get("handling", "agent"), format=c.get("format"),
                enum=c.get("enum"), labels=c["labels"], explain=c.get("explain", {}),
                synonyms=c.get("synonyms", {}), avoid=tuple(a.lower() for a in c.get("avoid", [])),
            )
        self.enums: dict[str, dict] = raw["enums"]
        self.documents: dict[str, dict] = raw["documents"]
        self.services: dict[str, dict] = yaml.safe_load((data_dir / "services.yaml").read_text(encoding="utf-8"))["services"]
        self.phrases: dict[str, dict] = yaml.safe_load((data_dir / "phrases.yaml").read_text(encoding="utf-8"))
        self._check()

    # ------------------------------------------------------------ integrity
    def _check(self) -> None:
        """Fail fast if the data files reference things that don't exist."""
        for doc, d in self.documents.items():
            for cid in d["provides"]:
                if cid not in self.concepts:
                    raise ValueError(f"document {doc} provides unknown concept {cid}")
        for sid, s in self.services.items():
            for r in s.get("eligibility", []):
                if r["message"] not in self.phrases:
                    raise ValueError(f"service {sid} rule {r['id']} uses unknown message {r['message']}")
            for d in s.get("documents", []):
                if d["type"] not in self.documents:
                    raise ValueError(f"service {sid} needs unknown document {d['type']}")
        for c in self.concepts.values():
            if c.enum and c.enum not in self.enums:
                raise ValueError(f"concept {c.id} uses unknown enum {c.enum}")

    # ------------------------------------------------------------ lookups
    @staticmethod
    def lang(lang: str | None) -> str:
        return lang if lang in SUPPORTED_LANGS else "en"

    def concept(self, cid: str) -> Concept:
        return self.concepts[cid]

    def label(self, cid: str, lang: str) -> str:
        c = self.concepts[cid]
        return c.labels.get(self.lang(lang)) or c.labels["en"]

    def explain(self, cid: str, lang: str) -> str:
        c = self.concepts[cid]
        return c.explain.get(self.lang(lang)) or c.explain.get("en", "")

    def doc_label(self, doc: str, lang: str) -> str:
        d = self.documents.get(doc)
        if not d:
            return doc
        return d["labels"].get(self.lang(lang)) or d["labels"]["en"]

    def service_label(self, sid: str, lang: str) -> str:
        s = self.services.get(sid) or self.services["unknown"]
        return s["labels"].get(self.lang(lang)) or s["labels"]["en"]

    def enum_label(self, enum: str, key: str, lang: str) -> str:
        e = self.enums.get(enum, {}).get(key)
        if not e:
            return key
        return e["labels"].get(self.lang(lang)) or e["labels"]["en"]

    def enum_match(self, enum: str, text: str) -> str | None:
        """Map free text ('महिला', 'F', 'Female') or a key to an enum key."""
        if text is None:
            return None
        t = re.sub(r"\s+", " ", str(text).strip().lower())
        if not t:
            return None
        values = self.enums.get(enum, {})
        if t in values:
            return t
        for key, v in values.items():
            cands = {m.lower() for m in v.get("match", [])} | {lbl.lower() for lbl in v["labels"].values()}
            if t in cands:
                return key
        return None

    def phrase(self, key: str, lang: str, **params) -> str:
        p = self.phrases.get(key)
        if p is None:
            raise KeyError(key)
        template = p.get(self.lang(lang)) or p["en"]
        return template.format_map(_SafeDict(params))

    def providers_of(self, cid: str) -> list[str]:
        return [doc for doc, d in self.documents.items() if cid in d["provides"]]


@lru_cache(maxsize=1)
def get_ontology() -> Ontology:
    return Ontology()
