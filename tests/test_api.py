"""HTTP surface: validation, auth, privacy, and the local-only model guard."""
import dataclasses
import json

import httpx
import pytest
from conftest import ok_report, ration_page, scholarship_step1
from fastapi.testclient import TestClient

from sahayak.main import create_app
from sahayak.providers import EgressError, Providers, check_egress, is_local_host


@pytest.fixture
def client(settings):
    return TestClient(create_app(settings))


def new_session(client, who="sample-priya", lang="en"):
    r = client.post("/api/sessions", json={"applicant_id": who, "lang": lang})
    assert r.status_code == 201
    return r.json()["session"]


def test_health_and_meta(client):
    assert client.get("/api/health").json()["ok"] is True
    meta = client.get("/api/meta").json()
    assert {"en", "hi", "ta"} <= set(meta["languages"])
    assert "scholarship" in meta["services"] and "unknown" not in meta["services"]
    assert {c["id"]: c["handling"] for c in meta["concepts"]}["auth.password"] == "never"


def test_token_required_when_configured(settings):
    c = TestClient(create_app(dataclasses.replace(settings, api_token="s3cret")))
    assert c.get("/api/health").status_code == 200                    # health stays open for monitoring
    assert c.get("/api/applicants").status_code == 401
    assert c.get("/api/applicants", headers={"X-Sahayak-Token": "wrong"}).status_code == 401
    assert c.get("/api/applicants", headers={"X-Sahayak-Token": "s3cret"}).status_code == 200
    assert c.get("/").status_code == 200                              # static pages need no token


def test_create_applicant_validates_documents(client):
    bad_type = {"name": "Test", "documents": [{"type": "passport", "fields": {}}]}
    assert client.post("/api/applicants", json=bad_type).status_code == 400
    wrong_field = {"name": "Test", "documents": [{"type": "aadhaar", "fields": {"bank.ifsc": "SBIN0000001"}}]}
    assert client.post("/api/applicants", json=wrong_field).status_code == 400
    bad_date = {"name": "Test", "documents": [{"type": "income_certificate", "issued_on": "yesterday",
                                               "fields": {"person.annual_income": "1"}}]}
    assert client.post("/api/applicants", json=bad_date).status_code == 400
    assert client.post("/api/applicants", json={"name": ""}).status_code == 422
    assert client.post("/api/applicants", json={"name": "T", "lang": "hindi"}).status_code == 422
    ok = {"name": "Asha Devi", "lang": "hi", "documents": [{"type": "aadhaar", "fields": {
        "person.name": "Asha Devi", "aadhaar.number": "9999 0011 2234"}}]}
    r = client.post("/api/applicants", json=ok)
    assert r.status_code == 201
    assert client.get(f"/api/applicants/{r.json()['id']}").json()["name"] == "Asha Devi"


def test_invalid_aadhaar_is_flagged_not_saved_as_fact(client):
    r = client.post("/api/applicants", json={"name": "X", "documents": [{"type": "aadhaar", "fields": {
        "person.name": "X", "aadhaar.number": "1234 5678 9012"}}]})
    aid = r.json()["id"]
    p = client.get(f"/api/applicants/{aid}/preview", params={"service": "scholarship"}).json()
    assert "aadhaar.number" not in {f["concept"] for f in p["facts"]}
    assert any("aadhaar" in f["id"] for f in p["flags"])


def test_session_flow_over_http(client):
    sid = new_session(client)
    ins = client.post(f"/api/sessions/{sid}/observe", json={"snapshot": scholarship_step1()}).json()
    assert ins["state"] == "eligibility"
    ins = client.post(f"/api/sessions/{sid}/reply", json={"text": "yes"}).json()
    ins = client.post(f"/api/sessions/{sid}/reply", json={"text": "yes"}).json()
    assert ins["kind"] == "fill"
    ins = client.post(f"/api/sessions/{sid}/report", json=ok_report(ins)).json()
    assert ins["state"] == "field"
    state = client.get(f"/api/sessions/{sid}").json()
    assert state["service"] == "scholarship" and any(t["status"] == "filled" for t in state["tasks"])
    assert client.get("/api/sessions/latest").json()["session"] == sid


def test_ended_session_returns_410(client):
    sid = new_session(client)
    client.delete(f"/api/sessions/{sid}")
    r = client.post(f"/api/sessions/{sid}/reply", json={"text": "yes"})
    assert r.status_code == 410 and r.json()["error"] == "expired"


def test_reply_length_is_bounded(client):
    sid = new_session(client)
    assert client.post(f"/api/sessions/{sid}/reply", json={"text": "x" * 501}).status_code == 422


def test_forget_removes_citizen_and_scrubs_audit(client):
    sid = new_session(client)
    client.post(f"/api/sessions/{sid}/observe", json={"snapshot": scholarship_step1()})
    assert client.get("/api/audit", params={"applicant": "sample-priya"}).json()
    assert client.delete("/api/applicants/sample-priya").status_code == 200
    assert client.get("/api/applicants/sample-priya").status_code == 404
    assert client.get("/api/audit", params={"applicant": "sample-priya"}).json() == []
    assert client.post(f"/api/sessions/{sid}/reply", json={"text": "yes"}).status_code == 410
    assert client.delete("/api/applicants/sample-priya").status_code == 404


def test_audit_never_holds_the_full_aadhaar(client):
    sid = new_session(client)
    ins = client.post(f"/api/sessions/{sid}/observe", json={"snapshot": scholarship_step1()}).json()
    for _ in range(3):
        ins = client.post(f"/api/sessions/{sid}/reply", json={"text": "yes"}).json()
        if ins["kind"] == "fill":
            client.post(f"/api/sessions/{sid}/report", json=ok_report(ins))
    log = json.dumps(client.get("/api/audit", params={"session": sid}).json())
    assert "999900112234" not in log and "9999 0011 2234" not in log


def test_scan_and_stt_say_clearly_when_no_local_model(client):
    r = client.post("/api/applicants/sample-priya/documents/scan", data={"doc_type": "aadhaar"},
                    files={"file": ("a.jpg", b"\xff\xd8\xff", "image/jpeg")})
    assert r.status_code == 501 and "SAHAYAK_VLM_URL" in r.json()["detail"]
    r = client.post("/api/stt", data={"lang": "hi"}, files={"audio": ("a.webm", b"1234", "audio/webm")})
    assert r.status_code == 501
    r = client.post("/api/applicants/sample-priya/documents/scan", data={"doc_type": "aadhaar"},
                    files={"file": ("a.txt", b"hello", "text/plain")})
    assert r.status_code == 415


def test_learned_maps_listed_and_deletable_but_builtin_maps_are_not(client):
    sid = new_session(client, "sample-lakshmi")
    ins = client.post(f"/api/sessions/{sid}/observe", json={"snapshot": ration_page()}).json()
    client.post(f"/api/sessions/{sid}/approve-map", json={"fields": ins["proposal"]["fields"], "service": "ration_card"})
    maps = client.get("/api/maps").json()
    learned = [m["portal"] for m in maps if m["learned"]]
    assert learned and learned[0].startswith("learned:")
    assert client.delete("/api/maps/scholarship").status_code == 400
    assert client.delete(f"/api/maps/{learned[0]}").status_code == 200
    assert not [m for m in client.get("/api/maps").json() if m["learned"]]


def test_approve_unknown_concept_rejected(client):
    sid = new_session(client, "sample-lakshmi")
    ins = client.post(f"/api/sessions/{sid}/observe", json={"snapshot": ration_page()}).json()
    fields = [dict(ins["proposal"]["fields"][0], concept="person.shoe_size")]
    r = client.post(f"/api/sessions/{sid}/approve-map", json={"fields": fields})
    assert r.status_code == 400 and r.json()["error"] == "bad_concept"


def test_language_tools(client):
    assert client.post("/api/tools/transliterate", json={"text": "राजेंद्र प्रसाद"}).json()["roman"] == "Rajendra Prasad"
    assert client.post("/api/tools/intent", json={"text": "haan ji"}).json()["kind"] == "yes"
    assert client.post("/api/tools/amount", json={"text": "ढाई लाख"}).json()["value"] == 250000


# ------------------------------------------------------------------ local-only models
@pytest.mark.parametrize("host,local", [
    ("localhost", True), ("127.0.0.1", True), ("192.168.1.20", True), ("10.0.0.5", True), ("gb10.local", True),
    ("8.8.8.8", False), ("", False),
])
def test_is_local_host(host, local):
    assert is_local_host(host) is local


def test_egress_guard_refuses_remote_models(settings):
    with pytest.raises(EgressError):
        check_egress("https://8.8.8.8/v1", allow_remote=False)
    assert check_egress("https://8.8.8.8/v1", allow_remote=True)
    p = Providers(dataclasses.replace(settings, llm_url="https://8.8.8.8/v1"))
    assert p.llm_url is None and "llm" in p.status()["errors"]


def test_llm_answer_is_validated_and_failures_degrade(settings):
    answers = iter(['{"concept": "person.district"}', '{"concept": "auth.otp"}', "not json", None])

    def handler(request):
        a = next(answers)
        if a is None:
            return httpx.Response(500)
        return httpx.Response(200, json={"choices": [{"message": {"content": a}}]})

    p = Providers(dataclasses.replace(settings, llm_url="http://127.0.0.1:8000/v1"),
                  client=httpx.Client(transport=httpx.MockTransport(handler)))
    allowed = ["person.district", "person.name"]
    assert p.suggest_concept("Zila", allowed) == "person.district"
    assert p.suggest_concept("Code", allowed) is None        # outside the allowed list: ignored
    assert p.suggest_concept("Zila", allowed) is None        # malformed answer
    assert p.suggest_concept("Zila", allowed) is None        # server error
