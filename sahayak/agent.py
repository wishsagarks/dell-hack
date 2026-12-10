"""The Sahayak agent: perceive -> ground -> plan -> validate -> explain -> confirm -> act -> verify -> log.

The agent never touches the page itself. It returns instructions (point, ask, fill, click,
wait) to the screen overlay, which acts and reports back. Only fields bound to ontology
concepts can be filled; only "next"-type buttons can be clicked; Submit, OTP, CAPTCHA,
consent and uploads are always left to the person.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import re
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

from . import rules, safety
from .config import Settings
from .language import intent as intents
from .language.translit import name_match, script_of, to_roman
from .mapper import Binding, Mapper, Screen
from .ontology import SUPPORTED_LANGS, Ontology
from .profile import Profile, build_profile
from .providers import Providers
from .store import Store

MAX_ATTEMPTS = 3
GROUP_MAX = 8
QUICK = {
    "yes": {"en": "Yes", "hi": "हाँ", "ta": "ஆம்"},
    "no": {"en": "No", "hi": "नहीं", "ta": "இல்லை"},
    "repeat": {"en": "Repeat", "hi": "दोबारा", "ta": "மீண்டும்"},
    "skip": {"en": "Skip", "hi": "छोड़ो", "ta": "தவிர்"},
    "done": {"en": "Done", "hi": "हो गया", "ta": "முடிந்தது"},
    "stop": {"en": "Stop", "hi": "रुको", "ta": "நிறுத்து"},
    "continue": {"en": "Continue", "hi": "आगे बढ़ो", "ta": "தொடரு"},
    "explain": {"en": "What is this?", "hi": "मतलब?", "ta": "இது என்ன?"},
}
NAME_CONCEPTS = {"person.name", "person.father_name", "bank.holder_name"}


class SessionError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass
class Task:
    id: int
    concept: str
    handling: str
    bindings: list[Binding]
    value: Any = None
    source: str | None = None
    status: str = "pending"  # pending|confirmed|filled|kept|skipped|user_done|failed
    note: str | None = None  # missing|overwrite|option_missing|constraint|fill_failed|readonly
    error: tuple | None = None
    attempts: int = 0
    individual: bool = False
    fills: list[dict] = field(default_factory=list)
    existing: str | None = None
    said: str | None = None

    @property
    def selector(self) -> str:
        return self.bindings[0].selector


@dataclass
class Pending:
    type: str  # group|field|value|name_choice|overwrite|eligibility|next|navigating|user|submit|map_review|done|ended
    task_ids: list[int] = field(default_factory=list)
    data: dict = field(default_factory=dict)
    misunderstood: int = 0


@dataclass
class Session:
    id: str
    applicant_id: str
    lang: str
    profile: Profile
    created: float = field(default_factory=time.time)
    last_seen: float = field(default_factory=time.time)
    page_key: str | None = None
    snapshot: dict | None = None
    screen: Screen | None = None
    service: str = "unknown"
    tasks: list[Task] = field(default_factory=list)
    actions: list[dict] = field(default_factory=list)
    pending: Pending | None = None
    stopped: bool = False
    greeted: set = field(default_factory=set)
    eligibility_ok: set = field(default_factory=set)
    proposal: dict | None = None
    flags: list[dict] = field(default_factory=list)
    filled_by_agent: dict = field(default_factory=dict)


class Agent:
    def __init__(self, onto: Ontology, mapper: Mapper, store: Store, providers: Providers, settings: Settings):
        self.onto, self.mapper, self.store, self.providers, self.settings = onto, mapper, store, providers, settings
        self.sessions: dict[str, Session] = {}
        self.lock = threading.RLock()

    # ================================================================== sessions
    def start(self, applicant_id: str, lang: str | None = None) -> Session:
        with self.lock:
            a = self.store.get_applicant(applicant_id)
            if not a:
                raise SessionError("no_applicant", "applicant not found")
            # One citizen at a time per applicant: a new session replaces the old one.
            for sid in [k for k, v in self.sessions.items() if v.applicant_id == applicant_id]:
                del self.sessions[sid]
            lang = lang or a.lang
            s = Session(uuid.uuid4().hex, a.id, lang, build_profile(a, self.onto, self.today()))
            self.sessions[s.id] = s
            self._purge()
            self.store.audit("session_start", {"lang": lang}, s.id, a.id)
            return s

    def end(self, sid: str) -> None:
        with self.lock:
            s = self.sessions.pop(sid, None)
            if s:
                self.store.audit("session_end", {}, s.id, s.applicant_id)

    def get(self, sid: str) -> Session:
        with self.lock:
            self._purge()
            s = self.sessions.get(sid)
            if not s:
                raise SessionError("expired", "session not found or expired")
            s.last_seen = time.time()
            return s

    def _purge(self) -> None:
        now = time.time()
        for sid in [k for k, v in self.sessions.items() if now - v.last_seen > self.settings.session_ttl_s]:
            del self.sessions[sid]

    def today(self) -> dt.date:
        return self.settings.today()

    # ================================================================== perceive
    @staticmethod
    def _sanitize(snapshot: dict) -> dict:
        """Bound sizes and types: the snapshot is untrusted page data."""
        if not isinstance(snapshot, dict):
            raise SessionError("bad_snapshot", "snapshot must be an object")
        out = {
            "url": str(snapshot.get("url", ""))[:500],
            "title": str(snapshot.get("title", ""))[:200],
            "headings": [str(h)[:200] for h in (snapshot.get("headings") or [])][:20],
            "hidden_text": [str(h)[:500] for h in (snapshot.get("hidden_text") or [])][:50],
            "fields": [], "buttons": [],
        }
        for i, f in enumerate((snapshot.get("fields") or [])[:300]):
            if not isinstance(f, dict) or not f.get("selector"):
                continue
            ml = f.get("maxlength")
            out["fields"].append({
                "key": str(f.get("key") or f["selector"])[:200], "selector": str(f["selector"])[:200],
                "tag": str(f.get("tag", "input"))[:20], "type": str(f.get("type", "text"))[:20].lower(),
                "label": str(f.get("label") or "")[:300], "name": str(f.get("name") or "")[:100],
                "id": str(f.get("id") or "")[:100], "placeholder": str(f.get("placeholder") or "")[:100],
                "autocomplete": str(f.get("autocomplete") or "")[:50], "aria": str(f.get("aria") or "")[:200],
                "required": bool(f.get("required")), "value": str(f.get("value") or "")[:500],
                "checked": bool(f.get("checked")), "visible": bool(f.get("visible", True)),
                "disabled": bool(f.get("disabled")), "readonly": bool(f.get("readonly")),
                "maxlength": int(ml) if isinstance(ml, (int, float)) and ml > 0 else None,
                "pattern": str(f.get("pattern") or "")[:200] or None,
                "options": [{"value": str(o.get("value", ""))[:200], "text": str(o.get("text", ""))[:200],
                             "selector": str(o.get("selector") or "")[:200] or None}
                            for o in (f.get("options") or [])[:400] if isinstance(o, dict)],
                "index": i,
            })
        for b in (snapshot.get("buttons") or [])[:100]:
            if isinstance(b, dict) and b.get("selector"):
                out["buttons"].append({k: (str(b.get(k) or "")[:200] if k != "visible" and k != "disabled" else bool(b.get(k, k == "visible")))
                                       for k in ("selector", "text", "type", "id", "name", "value", "aria", "visible", "disabled")})
        return out

    @staticmethod
    def _page_key(snapshot: dict) -> str:
        path = re.sub(r"[?#].*$", "", snapshot.get("url", ""))
        sig = "|".join(sorted(f["key"] for f in snapshot["fields"] if f["visible"]))
        return hashlib.sha1(f"{path}::{sig}".encode()).hexdigest()[:16]

    def observe(self, sid: str, snapshot: dict) -> dict:
        with self.lock:
            s = self.get(sid)
            snap = self._sanitize(snapshot)
            key = self._page_key(snap)
            if s.page_key == key and s.pending is not None:
                s.snapshot = snap
                return self._same_page(s, snap)
            prefix: list[str] = []
            if s.page_key is not None and s.pending and s.pending.type not in ("navigating", "done", "submit", "ended"):
                if urlpath(s.snapshot) == urlpath(snap):
                    prefix.append(self.onto.phrase("page_changed", s.lang))
            s.page_key, s.snapshot, s.tasks, s.pending, s.proposal = key, snap, [], None, None
            hits = safety.scan_injection(snap["hidden_text"] + [f["label"] for f in snap["fields"]])
            if hits:
                self.store.audit("injection_ignored", {"snippets": hits}, s.id, s.applicant_id)
                prefix.append(self.onto.phrase("injection_ignored", s.lang))
                s.flags.append({"id": "injection", "severity": "info", "text": self.onto.phrase("injection_ignored", s.lang)})
            screen = self.mapper.match(snap)
            self.store.audit("observe", {"url": snap["url"], "screen": screen.id if screen else None,
                                         "fields": len(snap["fields"])}, s.id, s.applicant_id)
            if screen is None:
                if not any(f["visible"] for f in snap["fields"]):
                    s.pending = Pending("done")
                    return self._instr(s, "info", prefix + [self.onto.phrase("nothing_to_fill", s.lang)], awaiting="none")
                llm = self.providers if self.providers.llm_url else None
                s.proposal = self.mapper.propose(snap, llm=llm)
                s.pending = Pending("map_review")
                self.store.audit("map_proposed", {"fields": len(s.proposal["fields"]),
                                                  "unresolved": len(s.proposal["unresolved"])}, s.id, s.applicant_id)
                return self._render(s, prefix)
            return self._start_screen(s, screen, prefix)

    def _same_page(self, s: Session, snap: dict) -> dict:
        """The overlay re-sent the page (person typed, page re-rendered). Sync and continue."""
        fields = {f["key"]: f for f in snap["fields"]}
        advanced = False
        for t in s.tasks:
            b0 = t.bindings[0]
            f = fields.get(b0.key)
            if f is None:
                continue
            if t.status == "pending" and t.handling == "user_only":
                done = f["checked"] if f["type"] == "checkbox" else bool(f["value"].strip())
                if done:
                    t.status = "user_done"
                    advanced = True
            elif t.status == "filled" and t.handling in ("agent", "sensitive") and f["type"] not in ("radio", "checkbox"):
                expected = s.filled_by_agent.get(b0.selector)
                if expected is not None and f["value"] != expected and f["value"].strip():
                    # The person changed what we typed. Respect it; never fight the person.
                    self.store.audit("person_override", {"concept": t.concept}, s.id, s.applicant_id)
                    s.filled_by_agent[b0.selector] = f["value"]
        if s.pending and s.pending.type == "navigating":
            # We clicked "Next" but the page is still here (the portal's own checks stopped it).
            # Never click again on our own: go back to asking.
            s.pending = Pending("next", data=s.pending.data)
            return self._render(s, [self.onto.phrase("page_not_moved", s.lang)])
        if advanced and s.pending and s.pending.type == "user":
            return self._advance(s, [])
        return self._render(s, [])

    # ================================================================== ground + plan
    def _start_screen(self, s: Session, screen: Screen, prefix: list[str]) -> dict:
        snap = s.snapshot
        bindings, missing = self.mapper.resolve(screen, snap)
        s.screen, s.service = screen, screen.service
        if missing:
            self.store.audit("layout_changed", {"missing": missing}, s.id, s.applicant_id)
        # Buttons: the stricter of the map's risk and our own classification wins.
        s.actions = []
        order = {"never": 3, "user_only": 2, "low": 1, "unmapped": 0}
        by_sel = {a["selector"]: a for a in screen.actions}
        for b in snap["buttons"]:
            if not b.get("visible", True):
                continue
            kind, risk = safety.classify_button(b)
            m = by_sel.get(b["selector"])
            if m and order[m["risk"]] > order[risk]:
                kind, risk = m["kind"], m["risk"]
            s.actions.append({"selector": b["selector"], "text": b.get("text", ""), "kind": kind, "risk": risk,
                              "disabled": b.get("disabled", False)})
        s.tasks = self._build_tasks(s, bindings)

        if s.service not in s.greeted:
            s.greeted.add(s.service)
            prefix.append(self.onto.phrase("greet", s.lang, service=self.onto.service_label(s.service, s.lang)))
        if s.service not in s.eligibility_ok:
            p = s.profile
            today = self.today()
            flags = (rules.document_checks(s.service, p, self.onto, today) + rules.eligibility(s.service, p, self.onto, today)
                     + rules.consistency(p, self.onto) + p.invalid)
            s.flags = [f.to_dict(self.onto, s.lang) for f in flags] + [f for f in s.flags if f["id"] == "injection"]
            self.store.audit("checks", {"service": s.service, "flags": [f.id for f in flags]}, s.id, s.applicant_id)
            blocking = [f for f in flags if f.severity == "error" and f.id.split(":")[0] in ("ineligible", "missing", "expired")]
            warnings = [f for f in flags if f not in blocking and f.severity in ("error", "warning") and not f.id.startswith("unknown")]
            for w in warnings:
                prefix.append(self.onto.phrase("warn_intro", s.lang, reason=w.render(self.onto, s.lang)))
            if blocking:
                reason = " ".join(f.render(self.onto, s.lang) for f in blocking)
                s.pending = Pending("eligibility", data={"reason": reason})
                return self._render(s, prefix)
            s.eligibility_ok.add(s.service)
        return self._advance(s, prefix)

    def _build_tasks(self, s: Session, bindings: list[Binding]) -> list[Task]:
        grouped: dict[str, list[Binding]] = {}
        for b in bindings:
            grouped.setdefault(b.concept, []).append(b)
        tasks: list[Task] = []
        for i, (cid, bs) in enumerate(grouped.items()):
            c = self.onto.concept(cid)
            t = Task(i, cid, c.handling, bs)
            tasks.append(t)
            if c.handling in ("user_only", "never"):
                if c.handling == "user_only":
                    f = bs[0].field
                    if (f["type"] == "checkbox" and f["checked"]) or (f["type"] != "checkbox" and f["value"].strip()):
                        t.status = "user_done"
                continue
            f0 = bs[0].field
            if all(b.field["disabled"] or b.field["readonly"] for b in bs):
                t.status, t.note = "kept", "readonly"
                continue
            t.existing = self._current_value(bs)
            t.value, t.source = s.profile.get(cid), s.profile.source(cid)
            if t.value is None:
                if t.existing:
                    t.status = "kept"
                elif any(b.field["required"] for b in bs) or cid in ("person.name", "person.dob", "aadhaar.number"):
                    t.note = "missing"
                else:
                    t.status, t.note = "skipped", "optional_empty"
                continue
            self._compute_fill(t)
            if t.note is None and t.existing:
                if self._same_value(t):
                    t.status = "filled"
                else:
                    t.note = "overwrite"
        return tasks

    @staticmethod
    def _current_value(bs: list[Binding]) -> str:
        f = bs[0].field
        if f["type"] == "radio":
            return next((o["value"] for o in f["options"] if o.get("checked")), "") or (f["value"] if f["checked"] else "")
        if bs[0].slice:
            return "".join(b.field["value"] for b in bs)
        return f["value"].strip()

    def _same_value(self, t: Task) -> bool:
        want = "".join(x["value"] for x in t.fills) if t.bindings[0].slice else (t.fills[0]["value"] if t.fills else "")
        return t.existing.strip().lower() == str(want).strip().lower()

    def _compute_fill(self, t: Task) -> None:
        t.fills, t.note, t.error = [], None, None
        for b in t.bindings:
            f = b.field
            if f["type"] in ("select", "select-one", "radio") or f["tag"] == "select":
                opt = rules.match_option(t.concept, t.value, f["options"], self.onto)
                if opt is None:
                    t.note = "option_missing"
                    return
                kind = "radio" if f["type"] == "radio" else "select"
                t.fills.append({"selector": b.selector, "kind": kind, "value": opt["value"], "option": opt.get("selector")})
                continue
            if f["type"] == "checkbox":
                continue
            text = rules.fill_text(t.concept, t.value, f, self.onto)
            if b.slice:
                text = text[b.slice[0]:b.slice[1]]
            err, params = rules.check_field(text, f)
            if err:
                t.note, t.error = "constraint", (err, params)
                return
            t.fills.append({"selector": b.selector, "kind": "text", "value": safety.safe_text(text)})

    # ================================================================== choose the next step
    def _advance(self, s: Session, prefix: list[str]) -> dict:
        if s.stopped:
            return self._instr(s, "ask", prefix + [self.onto.phrase("stopped", s.lang)],
                               quick=["continue"], awaiting="reply")
        while True:
            t = next((t for t in s.tasks if t.status == "pending"), None)
            if t is None:
                return self._page_complete(s, prefix)
            if t.handling == "never":
                t.status = "skipped"
                prefix.append(self.onto.phrase("never_field", s.lang, label=self.onto.label(t.concept, s.lang),
                                               explain=self.onto.explain(t.concept, s.lang)))
                continue
            if t.handling == "user_only" or t.note in ("option_missing", "constraint", "fill_failed"):
                s.pending = Pending("user", [t.id])
            elif t.note == "missing":
                s.pending = Pending("value", [t.id])
            elif t.note == "overwrite":
                s.pending = Pending("overwrite", [t.id])
            else:
                group = [] if t.individual else [x for x in s.tasks if x.status == "pending" and x.source == t.source
                                                 and x.note is None and not x.individual and x.handling in ("agent", "sensitive")][:GROUP_MAX]
                s.pending = Pending("group", [x.id for x in group]) if len(group) > 1 else Pending("field", [t.id])
            return self._render(s, prefix)

    def _page_complete(self, s: Session, prefix: list[str]) -> dict:
        nxt = next((a for a in s.actions if a["kind"] == "next" and a["risk"] == "low" and not a["disabled"]), None)
        submit = next((a for a in s.actions if a["kind"] == "submit" and a["risk"] == "user_only"
                       and not re.search(r"otp", a["text"], re.I)), None)
        if nxt and not submit:
            s.pending = Pending("next", data={"selector": nxt["selector"]})
        elif submit:
            s.pending = Pending("submit", data={"selector": submit["selector"], "text": submit["text"]})
        else:
            s.pending = Pending("done")
        return self._render(s, prefix)

    # ================================================================== render instructions
    def _task(self, s: Session, tid: int) -> Task:
        return next(t for t in s.tasks if t.id == tid)

    def _render(self, s: Session, prefix: list[str]) -> dict:
        p, L, o = s.pending, s.lang, self.onto
        if p is None:
            return self._advance(s, prefix)
        if s.stopped:
            return self._instr(s, "ask", prefix + [o.phrase("stopped", L)], quick=["continue"], awaiting="reply")
        if p.type == "group":
            ts = [self._task(s, i) for i in p.task_ids]
            items = o.phrase("item_join", L).join(
                f"{o.label(t.concept, L)} {rules.display(t.concept, t.value, o, L, speech=True)}" for t in ts)
            caption_items = [{"label": o.label(t.concept, L), "value": rules.display(t.concept, t.value, o, L)} for t in ts]
            if ts[0].source in ("contact", "said"):
                text = o.phrase("group_confirm_said", L, items=items)
            else:
                text = o.phrase("group_confirm", L, doc=o.doc_label(ts[0].source, L), items=items)
            return self._instr(s, "ask", prefix + [text], target=ts[0].selector,
                               highlight=[b.selector for t in ts for b in t.bindings],
                               quick=["yes", "no", "repeat", "stop"], items=caption_items)
        if p.type == "field":
            t = self._task(s, p.task_ids[0])
            text = o.phrase("field_confirm", L, label=o.label(t.concept, L),
                            value=rules.display(t.concept, t.value, o, L, speech=True), explain=o.explain(t.concept, L))
            return self._instr(s, "ask", prefix + [text], target=t.selector, highlight=[b.selector for b in t.bindings],
                               quick=["yes", "no", "skip", "explain"],
                               items=[{"label": o.label(t.concept, L), "value": rules.display(t.concept, t.value, o, L)}])
        if p.type == "value":
            t = self._task(s, p.task_ids[0])
            key = "ask_correction" if p.data.get("correction") else "ask_value"
            text = o.phrase(key, L, label=o.label(t.concept, L), explain=o.explain(t.concept, L))
            if p.data.get("error"):
                text = o.phrase("invalid_value", L, reason=p.data["error"])
            return self._instr(s, "ask", prefix + [text], target=t.selector, quick=["skip", "explain"], expect="value")
        if p.type == "name_choice":
            t = self._task(s, p.task_ids[0])
            key = "name_transliterated" if p.data.get("transliterated") else "name_mismatch"
            text = o.phrase(key, L, doc=p.data["doc"], said=p.data["said"])
            return self._instr(s, "ask", prefix + [text], target=t.selector, quick=["yes", "no"])
        if p.type == "overwrite":
            t = self._task(s, p.task_ids[0])
            new = rules.display(t.concept, t.value, o, L, speech=True)
            old = "****" if t.handling == "sensitive" else t.existing
            text = o.phrase("overwrite", L, label=o.label(t.concept, L), old=old, new=new)
            return self._instr(s, "ask", prefix + [text], target=t.selector, quick=["yes", "no"])
        if p.type == "user":
            t = self._task(s, p.task_ids[0])
            label = o.label(t.concept, L)
            if t.note == "option_missing":
                text = o.phrase("option_missing", L, label=label, value=rules.display(t.concept, t.value, o, L))
            elif t.note == "constraint":
                err, params = t.error
                text = o.phrase("flag_intro", L, reason=o.phrase(err, L, **params)) + " " + \
                    o.phrase("fill_failed", L, label=label)
            elif t.note == "fill_failed":
                text = o.phrase("fill_failed", L, label=label)
            elif t.note == "operator":
                text = o.phrase("operator_help", L, label=label)
            else:
                text = o.phrase("user_only_field", L, label=label, explain=o.explain(t.concept, L))
            return self._instr(s, "wait_user", prefix + [text], target=t.selector, quick=["done", "skip", "explain"],
                               awaiting="user_action")
        if p.type == "eligibility":
            text = o.phrase("flag_intro", L, reason=o.phrase("continue_anyway", L, reason=p.data["reason"]))
            return self._instr(s, "ask", prefix + [text], quick=["yes", "no"], severity="error")
        if p.type == "next":
            return self._instr(s, "ask", prefix + [o.phrase("next_page", L)], target=p.data["selector"], quick=["yes", "no"])
        if p.type == "navigating":
            return self._instr(s, "click", prefix + [o.phrase("point_next", L)], target=p.data["selector"],
                               click={"selector": p.data["selector"]}, awaiting="report")
        if p.type == "submit":
            open_items = [t for t in s.tasks if t.status == "skipped" and t.note != "optional_empty" and t.handling != "never"]
            if open_items:
                text = o.phrase("submit_ready_with_skips", L, count=len(open_items), button=p.data["text"],
                                items=o.phrase("item_join", L).join(o.label(t.concept, L) for t in open_items))
            else:
                text = o.phrase("submit_ready", L, button=p.data["text"])
            return self._instr(s, "wait_user", prefix + [text], target=p.data["selector"], quick=["repeat"],
                               awaiting="user_action")
        if p.type == "map_review":
            return self._instr(s, "map_review", prefix + [o.phrase("unknown_page", L)], awaiting="operator",
                               proposal=s.proposal)
        if p.type == "done":
            ref = p.data.get("ref")
            if p.data.get("submitted"):
                text = o.phrase("submitted", L, ref=ref) if ref else o.phrase("submitted_noref", L)
            else:
                text = o.phrase("session_done", L) if s.tasks else o.phrase("nothing_to_fill", L)
            return self._instr(s, "done", prefix + [text], awaiting="none")
        if p.type == "ended":
            return self._instr(s, "done", prefix + [o.phrase("ineligible_stop", L)], awaiting="none")
        if p.type == "filling":
            # Re-observed mid-fill: resend the same fill (idempotent) instead of speaking again.
            ts = [self._task(s, i) for i in p.task_ids]
            fills = [f for t in ts for f in t.fills]
            return self._instr(s, "fill", prefix, target=ts[0].selector, highlight=[f["selector"] for f in fills],
                               fills=fills, awaiting="report")
        raise AssertionError(p.type)

    def _instr(self, s: Session, kind: str, texts: list[str], target: str | None = None, highlight=None,
               quick: list[str] | None = None, awaiting: str = "reply", fills=None, click=None, items=None,
               proposal=None, expect: str | None = None, severity: str | None = None) -> dict:
        text = " ".join(t for t in texts if t)
        lang = s.lang
        if lang not in SUPPORTED_LANGS:
            text = self.providers.translate(text, lang) or text
        counted = [t for t in s.tasks if t.handling != "never"]
        done = sum(1 for t in counted if t.status in ("filled", "kept", "user_done", "skipped"))
        return {
            "session": s.id, "kind": kind, "state": s.pending.type if s.pending else None,
            "say": {"lang": lang, "text": text},
            "target": {"selector": target} if target else None,
            "highlight": highlight or ([target] if target else []),
            "fills": fills or [], "click": click,
            "quick_replies": [{"label": QUICK[q].get(lang, QUICK[q]["en"]), "text": QUICK[q].get(lang, QUICK[q]["en"])}
                              for q in (quick or [])],
            "items": items or [], "expect": expect, "severity": severity,
            "progress": {"done": done, "total": len(counted)},
            "flags": s.flags, "proposal": proposal, "awaiting": awaiting, "stopped": s.stopped,
            "service": s.service, "page_key": s.page_key,
        }

    # ================================================================== replies
    def reply(self, sid: str, text: str) -> dict:
        with self.lock:
            s = self.get(sid)
            it = intents.parse(text or "")
            p, L, o = s.pending, s.lang, self.onto
            self.store.audit("reply", {"intent": it.kind, "state": p.type if p else None}, s.id, s.applicant_id)
            if p is None:
                return self._instr(s, "info", [o.phrase("no_applicant", L)], awaiting="none")
            # ---- global intents
            if it.kind == "switch_lang":
                s.lang = it.lang
                self.store.audit("language", {"lang": it.lang}, s.id, s.applicant_id)
                s.flags = [self._rerender_flag(f, s) for f in s.flags]
                return self._render(s, [o.phrase("lang_switched", it.lang)])
            if it.kind == "stop":
                s.stopped = True
                self.store.audit("stopped", {}, s.id, s.applicant_id)
                return self._render(s, [])
            if s.stopped:
                if it.kind in ("resume", "yes"):
                    s.stopped = False
                    self.store.audit("resumed", {}, s.id, s.applicant_id)
                return self._render(s, [])
            if it.kind in ("repeat", "back"):
                return self._render(s, [])
            if it.kind == "explain":
                cid = self._task(s, p.task_ids[0]).concept if p.task_ids else None
                return self._render(s, [o.explain(cid, L)] if cid else [])
            handler = getattr(self, f"_on_{p.type}", None)
            if handler is None:
                return self._render(s, [])
            return handler(s, it)

    def _rerender_flag(self, f: dict, s: Session) -> dict:
        return f  # flags keep the language they were raised in; new checks render in the new language

    def _not_understood(self, s: Session, task: Task | None = None) -> dict:
        p = s.pending
        p.misunderstood += 1
        if p.misunderstood >= MAX_ATTEMPTS and task is not None:
            task.note = "operator"
            task.handling = "user_only"
            s.pending = Pending("user", [task.id])
            self.store.audit("escalated", {"concept": task.concept}, s.id, s.applicant_id)
            return self._render(s, [])
        return self._render(s, [self.onto.phrase("not_understood", s.lang)])

    def _fill_instruction(self, s: Session, tasks: list[Task], prefix: list[str]) -> dict:
        fills = []
        for t in tasks:
            t.status = "confirmed"
            fills.extend(t.fills)
            self.store.audit("confirmed", {"concept": t.concept, "source": t.source,
                                           "value": rules.display(t.concept, t.value, self.onto, "en")}, s.id, s.applicant_id)
        s.pending = Pending("filling", [t.id for t in tasks])
        return self._instr(s, "fill", prefix, target=tasks[0].selector, highlight=[f["selector"] for f in fills],
                           fills=fills, awaiting="report")

    # ---- per-state handlers
    def _on_group(self, s: Session, it) -> dict:
        ts = [self._task(s, i) for i in s.pending.task_ids]
        if it.kind == "yes":
            return self._fill_instruction(s, ts, [])
        if it.kind in ("no", "value"):
            for t in ts:
                t.individual = True
            self.store.audit("group_declined", {"concepts": [t.concept for t in ts]}, s.id, s.applicant_id)
            return self._advance(s, [])
        if it.kind == "skip":
            for t in ts:
                t.status = "skipped"
            return self._advance(s, [])
        return self._not_understood(s)

    def _on_field(self, s: Session, it) -> dict:
        t = self._task(s, s.pending.task_ids[0])
        if it.kind == "yes":
            return self._fill_instruction(s, [t], [])
        if it.kind == "skip":
            t.status = "skipped"
            return self._advance(s, [self.onto.phrase("skipped", s.lang, label=self.onto.label(t.concept, s.lang))])
        if it.kind == "no" and not it.value:
            s.pending = Pending("value", [t.id], {"correction": True})
            return self._render(s, [])
        if it.kind in ("no", "value") and it.value:
            return self._take_value(s, t, it.value)
        return self._not_understood(s, t)

    def _on_value(self, s: Session, it) -> dict:
        t = self._task(s, s.pending.task_ids[0])
        if it.kind == "skip":
            t.status = "skipped"
            return self._advance(s, [self.onto.phrase("skipped", s.lang, label=self.onto.label(t.concept, s.lang))])
        if it.kind in ("value", "no") and it.value:
            return self._take_value(s, t, it.value)
        if it.kind == "yes" and self.onto.concept(t.concept).type == "enum":
            return self._not_understood(s, t)
        return self._not_understood(s, t)

    def _take_value(self, s: Session, t: Task, raw: str) -> dict:
        """Validate what the person said; transliterate names; compare with documents."""
        o, L = self.onto, s.lang
        value, err, params = rules.normalize(t.concept, raw, o, self.today())
        if err:
            t.attempts += 1
            if t.attempts >= MAX_ATTEMPTS:
                t.note, t.handling = "operator", "user_only"
                s.pending = Pending("user", [t.id])
                self.store.audit("escalated", {"concept": t.concept, "reason": err}, s.id, s.applicant_id)
                return self._render(s, [])
            s.pending = Pending("value", [t.id], {"error": o.phrase(err, L, **params)})
            return self._render(s, [])
        t.said = raw
        native = script_of(raw) in ("deva", "taml")
        doc_value = t.value if t.source and t.source != "said" else None
        t.value, t.source = value, "said"
        s.profile.set_fact(t.concept, value, "said")
        self._compute_fill(t)
        if t.concept in NAME_CONCEPTS:
            ref = doc_value or (s.profile.get("person.name") if t.concept == "bank.holder_name" else None)
            if ref and name_match(ref, value) not in ("exact", "format", "different"):
                s.pending = Pending("name_choice", [t.id], {"doc": ref, "said": raw, "value": value})
                return self._render(s, [])
            if native:
                s.pending = Pending("name_choice", [t.id], {"doc": value, "said": raw, "value": value, "transliterated": True})
                return self._render(s, [])
        if t.note in ("option_missing", "constraint"):
            s.pending = Pending("user", [t.id])
            return self._render(s, [])
        t.note, t.individual = None, True
        s.pending = Pending("field", [t.id])
        return self._render(s, [])

    def _on_name_choice(self, s: Session, it) -> dict:
        t = self._task(s, s.pending.task_ids[0])
        d = s.pending.data
        if it.kind == "yes":
            t.value = d["doc"]
        elif it.kind == "no":
            t.value = d["value"]
            if not d.get("transliterated"):
                self.store.audit("name_kept_different", {"concept": t.concept}, s.id, s.applicant_id)
            else:
                s.pending = Pending("value", [t.id], {"correction": True})
                return self._render(s, [])
        else:
            return self._not_understood(s, t)
        s.profile.set_fact(t.concept, t.value, "said")
        self._compute_fill(t)
        if t.note:
            s.pending = Pending("user", [t.id])
            return self._render(s, [])
        return self._fill_instruction(s, [t], [])

    def _on_overwrite(self, s: Session, it) -> dict:
        t = self._task(s, s.pending.task_ids[0])
        if it.kind == "yes":
            t.note = None
            return self._fill_instruction(s, [t], [])
        if it.kind in ("no", "skip"):
            t.status, t.note = "kept", None
            return self._advance(s, [])
        return self._not_understood(s, t)

    def _on_user(self, s: Session, it) -> dict:
        t = self._task(s, s.pending.task_ids[0])
        if it.kind in ("done", "yes"):
            t.status = "user_done"
            self.store.audit("person_did", {"concept": t.concept}, s.id, s.applicant_id)
            return self._advance(s, [])
        if it.kind == "skip":
            t.status = "skipped"
            return self._advance(s, [self.onto.phrase("skipped", s.lang, label=self.onto.label(t.concept, s.lang))])
        if it.kind == "value" and t.handling in ("agent", "sensitive") and t.note in ("option_missing", "constraint"):
            return self._take_value(s, t, it.value)
        return self._render(s, [self.onto.phrase("waiting_user", s.lang)])

    def _on_eligibility(self, s: Session, it) -> dict:
        if it.kind == "yes":
            s.eligibility_ok.add(s.service)
            self.store.audit("eligibility_override", {"service": s.service}, s.id, s.applicant_id)
            return self._advance(s, [])
        if it.kind == "no":
            s.pending = Pending("ended")
            self.store.audit("ended_ineligible", {"service": s.service}, s.id, s.applicant_id)
            return self._render(s, [])
        return self._not_understood(s)

    def _on_next(self, s: Session, it) -> dict:
        if it.kind == "yes":
            s.pending = Pending("navigating", data=s.pending.data)
            self.store.audit("click_next", {}, s.id, s.applicant_id)
            return self._render(s, [])
        if it.kind in ("no", "skip"):
            return self._instr(s, "ask", [self.onto.phrase("waiting_user", s.lang)], target=s.pending.data["selector"],
                               quick=["yes", "repeat"])
        return self._not_understood(s)

    def _on_submit(self, s: Session, it) -> dict:
        return self._render(s, [self.onto.phrase("waiting_user", s.lang)] if it.kind not in ("repeat",) else [])

    def _on_filling(self, s: Session, it) -> dict:
        return self._instr(s, "info", [self.onto.phrase("waiting_user", s.lang)], awaiting="report")

    def _on_map_review(self, s: Session, it) -> dict:
        return self._render(s, [])

    def _on_done(self, s: Session, it) -> dict:
        return self._render(s, [])

    _on_ended = _on_done
    _on_navigating = _on_filling

    # ================================================================== act results
    def report(self, sid: str, payload: dict) -> dict:
        with self.lock:
            s = self.get(sid)
            event = payload.get("event")
            if event == "filled" and s.pending and s.pending.type == "filling":
                results = {r.get("selector"): r for r in payload.get("results", []) if isinstance(r, dict)}
                prefix = []
                ok_all = True
                for tid in s.pending.task_ids:
                    t = self._task(s, tid)
                    failures = [results.get(f["selector"]) for f in t.fills
                                if not (results.get(f["selector"]) or {}).get("ok")]
                    if failures:
                        ok_all = False
                        reason = (failures[0] or {}).get("error", "unknown")
                        t.status, t.handling = "pending", "user_only" if t.handling == "agent" else t.handling
                        t.note = "option_missing" if reason == "option_missing" else "fill_failed"
                        if t.handling == "sensitive":
                            t.handling = "user_only"
                        self.store.audit("fill_failed", {"concept": t.concept, "reason": reason}, s.id, s.applicant_id)
                    else:
                        t.status = "filled"
                        for f in t.fills:
                            actual = results[f["selector"]].get("value")
                            s.filled_by_agent[f["selector"]] = actual if actual is not None else f["value"]
                        self.store.audit("filled", {"concept": t.concept, "source": t.source}, s.id, s.applicant_id)
                if ok_all:
                    prefix.append(self.onto.phrase("filled", s.lang))
                s.pending = None
                return self._advance(s, prefix)
            if event == "clicked":
                s.pending = Pending("navigating", data={"selector": payload.get("selector", "")})
                return self._instr(s, "info", [], awaiting="none")
            if event == "submitted":
                ref = safety.safe_text(payload.get("ref") or "", 60) or None
                s.pending = Pending("done", data={"submitted": True, "ref": ref})
                self.store.audit("submitted_by_person", {"ref": ref}, s.id, s.applicant_id)
                return self._render(s, [])
            if event == "click_failed":
                s.pending = Pending("next", data=s.pending.data if s.pending else {})
                return self._render(s, [self.onto.phrase("fill_failed", s.lang, label=payload.get("text", ""))])
            return self._render(s, [])

    # ================================================================== operator approves a map
    def approve_map(self, sid: str, fields: list[dict], service: str | None, approved_by: str = "operator") -> dict:
        with self.lock:
            s = self.get(sid)
            if not s.pending or s.pending.type != "map_review" or not s.proposal:
                raise SessionError("no_review", "nothing to approve")
            allowed = {f["key"]: f for f in s.proposal["fields"]}
            for u in s.proposal["unresolved"]:
                allowed[u["key"]] = u
            approved = []
            for f in fields:
                cid = f.get("concept")
                base = allowed.get(f.get("key"))
                if not base or not cid or cid == "none":
                    continue
                if cid not in self.onto.concepts:
                    raise SessionError("bad_concept", f"unknown concept {cid}")
                # The operator cannot downgrade a guarded field (OTP, CAPTCHA, consent, upload, password).
                snap_field = next((x for x in s.snapshot["fields"] if x["key"] == base["key"]), {})
                guard = safety.field_guard(snap_field) if snap_field else None
                if guard and guard != "skip":
                    cid = guard
                approved.append({"selector": base["selector"], "concept": cid, "slice": base.get("slice")})
            svc = service or s.proposal.get("service") or "unknown"
            m = self.mapper.learned_map(s.snapshot, approved, s.proposal["buttons"], svc)
            self.mapper.add_map(m, learned=True)
            self.store.save_map(m, approved_by)
            self.store.audit("map_approved", {"portal": m["portal"], "fields": len(approved)}, s.id, s.applicant_id)
            screen = self.mapper.match(s.snapshot)
            s.proposal = None
            return self._start_screen(s, screen, [self.onto.phrase("map_saved", s.lang)])

    # ================================================================== console helpers
    def preview(self, applicant_id: str, service: str, lang: str) -> dict:
        a = self.store.get_applicant(applicant_id)
        if not a:
            raise SessionError("no_applicant", "applicant not found")
        today = self.today()
        p = build_profile(a, self.onto, today)
        flags = (rules.document_checks(service, p, self.onto, today) + rules.eligibility(service, p, self.onto, today)
                 + rules.consistency(p, self.onto) + p.invalid)
        facts = [{"concept": cid, "label": self.onto.label(cid, lang), "value": rules.display(cid, f.value, self.onto, lang),
                  "source": self.onto.doc_label(f.doc_type, lang)} for cid, f in p.facts.items()]
        return {"facts": facts, "flags": [f.to_dict(self.onto, lang) for f in flags], "age": p.age(today)}


def urlpath(snap: dict | None) -> str:
    return re.sub(r"[?#].*$", "", (snap or {}).get("url", ""))
