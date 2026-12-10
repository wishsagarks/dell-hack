"""HTTP API and static web app. Run: uvicorn sahayak.main:app --host 127.0.0.1 --port 8765"""
from __future__ import annotations

import json
import logging
import re

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

from . import rules
from .agent import Agent, SessionError
from .config import DATA_DIR, WEB_DIR, Settings
from .language import intent as intents
from .language.numbers import parse_amount, speak_amount
from .language.translit import name_match, to_roman
from .mapper import Mapper
from .ontology import SUPPORTED_LANGS, Ontology
from .profile import Applicant, Document, build_profile
from .providers import Providers
from .store import Store

log = logging.getLogger("sahayak")
MAX_UPLOAD = 8 * 1024 * 1024


class DocumentIn(BaseModel):
    type: str
    fields: dict[str, str] = Field(default_factory=dict)
    issued_on: str | None = None

    @field_validator("fields")
    @classmethod
    def _limit(cls, v):
        if len(v) > 40:
            raise ValueError("too many fields")
        return {str(k)[:60]: str(val)[:300] for k, val in v.items() if val is not None and str(val).strip()}


class ApplicantIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    lang: str = Field(default="hi", pattern=r"^[a-z]{2}$")
    contact: dict[str, str] = Field(default_factory=dict)
    documents: list[DocumentIn] = Field(default_factory=list, max_length=20)


class SessionIn(BaseModel):
    applicant_id: str
    lang: str | None = Field(default=None, pattern=r"^[a-z]{2}$")


class ObserveIn(BaseModel):
    snapshot: dict


class ReplyIn(BaseModel):
    text: str = Field(max_length=500)


class ApproveIn(BaseModel):
    fields: list[dict] = Field(max_length=300)
    service: str | None = None
    approved_by: str = Field(default="operator", max_length=60)


class TextIn(BaseModel):
    text: str = Field(max_length=500)
    reference: str | None = Field(default=None, max_length=200)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    onto = Ontology()
    mapper = Mapper(onto)
    store = Store(settings.db_path)
    providers = Providers(settings)
    agent = Agent(onto, mapper, store, providers, settings)

    for m in store.list_maps():
        try:
            mapper.add_map(m, learned=True)
        except ValueError as e:
            log.warning("skipping stored map %s: %s", m.get("portal"), e)

    if settings.seed_samples:
        samples = json.loads((DATA_DIR / "samples.json").read_text(encoding="utf-8"))["applicants"]
        for raw in samples:
            if not store.get_applicant(raw["id"]):
                store.save_applicant(Applicant.from_dict(raw))

    app = FastAPI(title="Sahayak", version="1.0.0")
    app.state.agent, app.state.store, app.state.onto, app.state.mapper = agent, store, onto, mapper
    app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

    @app.middleware("http")
    async def token_guard(request: Request, call_next):
        if settings.api_token and request.url.path.startswith("/api/") and request.url.path != "/api/health" \
                and request.method != "OPTIONS":
            if request.headers.get("x-sahayak-token") != settings.api_token:
                return JSONResponse({"error": "unauthorized", "message": "missing or wrong X-Sahayak-Token"}, 401)
        return await call_next(request)

    @app.exception_handler(SessionError)
    async def session_error(_: Request, e: SessionError):
        code = {"expired": 410, "no_applicant": 404}.get(e.code, 400)
        return JSONResponse({"error": e.code, "message": str(e)}, code)

    def _validate_doc(d: DocumentIn) -> Document:
        if d.type not in onto.documents:
            raise HTTPException(400, f"unknown document type {d.type}")
        allowed = set(onto.documents[d.type]["provides"]) | {"doc.name"}
        bad = [k for k in d.fields if k not in allowed]
        if bad:
            raise HTTPException(400, f"{d.type} does not provide {', '.join(bad)}")
        if d.issued_on and not rules.parse_date(d.issued_on):
            raise HTTPException(400, "issued_on must be a date like 15/08/2025")
        return Document(type=d.type, fields=d.fields, issued_on=d.issued_on, source="manual")

    # ------------------------------------------------------------------ meta
    @app.get("/api/health")
    def health():
        return {"ok": True, "providers": providers.status(), "sessions": len(agent.sessions),
                "maps": [s.portal + "/" + s.id for s in mapper.screens], "token_required": bool(settings.api_token)}

    @app.get("/api/meta")
    def meta(lang: str = "en"):
        return {
            "languages": list(SUPPORTED_LANGS),
            "services": {k: onto.service_label(k, lang) for k in onto.services if k != "unknown"},
            "documents": {k: {"label": onto.doc_label(k, lang),
                              "fields": [{"concept": c, "label": onto.label(c, lang)} for c in v["provides"]]}
                          for k, v in onto.documents.items()},
            "concepts": [{"id": c.id, "label": onto.label(c.id, lang), "handling": c.handling}
                         for c in onto.concepts.values()],
        }

    # ------------------------------------------------------------------ applicants
    def _summary(a: Applicant) -> dict:
        return {"id": a.id, "name": a.name, "lang": a.lang, "sample": a.sample,
                "documents": [{"id": d.id, "type": d.type, "label": onto.doc_label(d.type, "en"), "issued_on": d.issued_on,
                               "source": d.source} for d in a.documents]}

    @app.get("/api/applicants")
    def list_applicants():
        return [_summary(a) for a in store.list_applicants()]

    @app.get("/api/applicants/{aid}")
    def get_applicant(aid: str):
        a = store.get_applicant(aid)
        if not a:
            raise HTTPException(404, "not found")
        return _summary(a)

    @app.post("/api/applicants", status_code=201)
    def create_applicant(body: ApplicantIn):
        docs = [_validate_doc(d) for d in body.documents]
        contact = {k: v for k, v in body.contact.items() if k in onto.documents["contact"]["provides"]}
        a = Applicant(name=body.name.strip(), lang=body.lang, documents=docs, contact=contact)
        store.save_applicant(a)
        store.audit("applicant_created", {"documents": [d.type for d in docs]}, applicant=a.id)
        return _summary(a)

    @app.post("/api/applicants/{aid}/documents", status_code=201)
    def add_document(aid: str, body: DocumentIn):
        a = store.get_applicant(aid)
        if not a:
            raise HTTPException(404, "not found")
        doc = _validate_doc(body)
        a.documents = [d for d in a.documents if d.type != doc.type] + [doc]  # one per type: newest wins
        store.save_applicant(a)
        store.audit("document_added", {"type": doc.type}, applicant=a.id)
        return _summary(a)

    @app.delete("/api/applicants/{aid}/documents/{doc_id}")
    def delete_document(aid: str, doc_id: str):
        a = store.get_applicant(aid)
        if not a:
            raise HTTPException(404, "not found")
        a.documents = [d for d in a.documents if d.id != doc_id]
        store.save_applicant(a)
        return _summary(a)

    @app.post("/api/applicants/{aid}/documents/scan")
    async def scan_document(aid: str, doc_type: str = Form(...), file: UploadFile = File(...)):
        if doc_type not in onto.documents:
            raise HTTPException(400, "unknown document type")
        if not store.get_applicant(aid):
            raise HTTPException(404, "not found")
        if not (file.content_type or "").startswith("image/"):
            raise HTTPException(415, "upload a photo or scan (image)")
        data = await file.read(MAX_UPLOAD + 1)
        if len(data) > MAX_UPLOAD:
            raise HTTPException(413, "image larger than 8 MB")
        fields = providers.extract_document(data, file.content_type, doc_type, onto.documents[doc_type]["provides"])
        if fields is None:
            raise HTTPException(501, "No local vision model is configured (SAHAYAK_VLM_URL). Enter the fields by hand.")
        issued = fields.pop("issued_on", None)
        # Returned for the operator to check; nothing is saved until they confirm.
        return {"type": doc_type, "fields": fields, "issued_on": issued, "needs_review": True}

    @app.delete("/api/applicants/{aid}")
    def forget_applicant(aid: str):
        for sid in [k for k, v in agent.sessions.items() if v.applicant_id == aid]:
            agent.end(sid)
        if not store.forget_applicant(aid):
            raise HTTPException(404, "not found")
        return {"forgotten": aid}

    @app.get("/api/applicants/{aid}/preview")
    def preview(aid: str, service: str = "scholarship", lang: str = "en"):
        if service not in onto.services:
            raise HTTPException(400, "unknown service")
        return agent.preview(aid, service, lang)

    # ------------------------------------------------------------------ sessions
    @app.post("/api/sessions", status_code=201)
    def start_session(body: SessionIn):
        s = agent.start(body.applicant_id, body.lang)
        a = store.get_applicant(body.applicant_id)
        return {"session": s.id, "lang": s.lang, "applicant": {"id": a.id, "name": a.name}}

    @app.get("/api/sessions/latest")
    def latest_session():
        """The overlay (e.g. injected by the browser extension) pairs with the operator's newest session."""
        agent._purge()
        if not agent.sessions:
            raise HTTPException(404, "no active session")
        s = max(agent.sessions.values(), key=lambda x: x.created)
        a = store.get_applicant(s.applicant_id)
        return {"session": s.id, "lang": s.lang, "applicant": {"id": s.applicant_id, "name": a.name if a else ""}}

    @app.get("/api/sessions/{sid}")
    def session_state(sid: str):
        s = agent.get(sid)
        return {"session": s.id, "lang": s.lang, "state": s.pending.type if s.pending else None,
                "service": s.service, "stopped": s.stopped, "applicant": s.applicant_id,
                "tasks": [{"concept": t.concept, "status": t.status, "note": t.note} for t in s.tasks]}

    @app.post("/api/sessions/{sid}/observe")
    def observe(sid: str, body: ObserveIn):
        return agent.observe(sid, body.snapshot)

    @app.post("/api/sessions/{sid}/reply")
    def reply(sid: str, body: ReplyIn):
        return agent.reply(sid, body.text)

    @app.post("/api/sessions/{sid}/report")
    def report(sid: str, body: dict):
        return agent.report(sid, body)

    @app.post("/api/sessions/{sid}/approve-map")
    def approve(sid: str, body: ApproveIn):
        return agent.approve_map(sid, body.fields, body.service, body.approved_by)

    @app.delete("/api/sessions/{sid}")
    def end_session(sid: str):
        agent.end(sid)
        return {"ended": sid}

    @app.post("/api/stt")
    async def stt(lang: str = Form("hi"), audio: UploadFile = File(...)):
        data = await audio.read(MAX_UPLOAD + 1)
        if len(data) > MAX_UPLOAD:
            raise HTTPException(413, "audio too long")
        text = providers.transcribe(data, audio.content_type or "audio/webm", lang)
        if text is None:
            raise HTTPException(501, "No local speech model is configured (SAHAYAK_STT_URL).")
        return {"text": text}

    # ------------------------------------------------------------------ audit & maps
    @app.get("/api/audit")
    def audit(session: str | None = None, applicant: str | None = None, limit: int = 200):
        return store.audit_log(session, applicant, min(max(limit, 1), 1000))

    @app.get("/api/maps")
    def maps():
        return [{"portal": s.portal, "screen": s.id, "service": s.service, "learned": s.learned,
                 "fields": len(s.fields)} for s in mapper.screens]

    @app.delete("/api/maps/{portal:path}")
    def delete_map(portal: str):
        if not portal.startswith("learned:"):
            raise HTTPException(400, "only learned maps can be deleted")
        store.delete_map(portal)
        mapper.screens = [s for s in mapper.screens if s.portal != portal]
        return {"deleted": portal}

    # ------------------------------------------------------------------ language tools (demo + debugging)
    @app.post("/api/tools/transliterate")
    def transliterate(body: TextIn):
        roman = to_roman(body.text)
        out = {"roman": roman}
        if body.reference:
            out["match"] = name_match(body.reference, roman)
        return out

    @app.post("/api/tools/intent")
    def intent(body: TextIn):
        it = intents.parse(body.text)
        return {"kind": it.kind, "value": it.value, "lang": it.lang}

    @app.post("/api/tools/amount")
    def amount(body: TextIn):
        v = parse_amount(body.text)
        return {"value": v, "en": speak_amount(v, "en") if v is not None else None,
                "hi": speak_amount(v, "hi") if v is not None else None, "ta": speak_amount(v, "ta") if v is not None else None}

    if WEB_DIR.exists():
        app.mount("/", StaticFiles(directory=str(WEB_DIR), html=True), name="web")
    return app


app = create_app()
