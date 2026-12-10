"""Applicants, their documents, and the profile built from them (every fact keeps its source)."""
from __future__ import annotations

import datetime as dt
import uuid
from dataclasses import asdict, dataclass, field
from typing import Any

from . import rules
from .ontology import Ontology


@dataclass
class Document:
    type: str
    fields: dict[str, str]
    issued_on: str | None = None
    source: str = "manual"  # sample | manual | vlm
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])

    def printed_name(self) -> str | None:
        """The person's name as printed on this document."""
        if self.type == "aadhaar":
            return self.fields.get("person.name")
        if self.type == "bank_passbook":
            return self.fields.get("bank.holder_name")
        return self.fields.get("doc.name")


@dataclass
class Applicant:
    name: str
    lang: str = "hi"
    documents: list[Document] = field(default_factory=list)
    contact: dict[str, str] = field(default_factory=dict)
    sample: bool = False
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])

    def to_dict(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_dict(d: dict) -> "Applicant":
        docs = [Document(**doc) for doc in d.get("documents", [])]
        return Applicant(name=d["name"], lang=d.get("lang", "hi"), documents=docs,
                         contact=d.get("contact", {}), sample=d.get("sample", False), id=d.get("id") or uuid.uuid4().hex[:12])


@dataclass
class Fact:
    value: Any
    doc_type: str
    doc_id: str | None


@dataclass
class Profile:
    applicant: Applicant
    facts: dict[str, Fact]
    all_facts: dict[str, list[Fact]]
    invalid: list[rules.Flag]

    @property
    def documents(self) -> list[Document]:
        return self.applicant.documents

    def get(self, cid: str):
        f = self.facts.get(cid)
        return f.value if f else None

    def source(self, cid: str) -> str | None:
        f = self.facts.get(cid)
        return f.doc_type if f else None

    def document(self, doc_type: str) -> Document | None:
        return next((d for d in self.applicant.documents if d.type == doc_type), None)

    def age(self, today: dt.date) -> int | None:
        dob = self.get("person.dob")
        return rules.age_on(dob, today) if dob else None

    def set_fact(self, cid: str, value: Any, doc_type: str = "contact") -> None:
        self.facts[cid] = Fact(value, doc_type, None)


def build_profile(applicant: Applicant, onto: Ontology, today: dt.date) -> Profile:
    """Collect facts from documents in order of trust (ontology document order), then contact details."""
    facts: dict[str, Fact] = {}
    all_facts: dict[str, list[Fact]] = {}
    invalid: list[rules.Flag] = []
    doc_order = list(onto.documents)
    docs = sorted(applicant.documents, key=lambda d: doc_order.index(d.type) if d.type in doc_order else 99)
    sources = [(d.type, d.id, d.fields) for d in docs] + [("contact", None, applicant.contact)]
    for doc_type, doc_id, fields in sources:
        allowed = set(onto.documents.get(doc_type, {}).get("provides", []))
        for cid, raw in fields.items():
            if cid not in onto.concepts or (allowed and cid not in allowed):
                continue
            value, err, params = rules.normalize(cid, raw, onto, today)
            if err:
                invalid.append(rules.Flag(f"invalid:{doc_type}:{cid}", "warning", err, params, cid))
                continue
            fact = Fact(value, doc_type, doc_id)
            all_facts.setdefault(cid, []).append(fact)
            facts.setdefault(cid, fact)
    return Profile(applicant, facts, all_facts, invalid)
