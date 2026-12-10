"""The agent loop end to end, without a browser: every branch a real conversation can take."""
import json
import time

import pytest
from conftest import (F, SELECT, ok_report, pension_page, ration_page, scholarship_step1, scholarship_step2,
                      with_values)

from sahayak.agent import SessionError

AADHAAR = {"sample-priya": "999900112234", "sample-ramesh": "999900445565", "sample-lakshmi": "999900778897"}


def say(ins):
    return ins["say"]["text"]


def start(agent, who="sample-priya", lang="en", page=None):
    s = agent.start(who, lang)
    return s, agent.observe(s.id, page or scholarship_step1())


def past_eligibility(agent, sid, ins):
    if ins["state"] == "eligibility":
        ins = agent.reply(sid, "yes")
    return ins


def autopilot(agent, sid, ins, says=None, limit=40):
    """Answer yes to everything the person may answer; report fills as successful; do person-only steps."""
    says = says if says is not None else []
    for _ in range(limit):
        says.append(say(ins))
        st = ins["state"]
        if st in ("eligibility", "group", "field", "next"):
            ins = agent.reply(sid, "yes")
        elif st == "filling":
            ins = agent.report(sid, ok_report(ins))
        elif st == "user":
            ins = agent.reply(sid, "done")
        elif st == "value":
            ins = agent.reply(sid, "skip")     # a fact no document has: the person chooses to leave it
        else:
            return ins, says
    raise AssertionError("conversation did not settle")


# ------------------------------------------------------------------ the happy path and its shape
def test_greets_and_blocks_on_expired_certificate(agent):
    _, ins = start(agent)
    assert ins["state"] == "eligibility" and ins["severity"] == "error"
    assert "income certificate" in say(ins).lower() and "Namaste" in say(ins)
    assert any(f["id"] == "expired:income_certificate" for f in ins["flags"])


def test_declining_on_ineligibility_ends_politely(agent):
    s, ins = start(agent)
    ins = agent.reply(s.id, "no")
    assert ins["state"] == "ended" and ins["kind"] == "done" and ins["fills"] == []
    assert any(e["event"] == "ended_ineligible" for e in agent.store.audit_log(session=s.id))


def test_group_confirmation_fills_one_document_at_once(agent):
    s, ins = start(agent)
    ins = past_eligibility(agent, s.id, ins)
    assert ins["state"] == "group" and "Aadhaar" in say(ins)
    assert {i["label"] for i in ins["items"]} >= {"Applicant's name", "Aadhaar number"}
    ins = agent.reply(s.id, "haan ji")
    assert ins["kind"] == "fill"
    fills = {f["selector"]: f["value"] for f in ins["fills"]}
    assert fills["#fullName"] == "Priya Kumari" and fills["#dob"] == "2006-03-14"
    assert fills["#state"] == "BR" and fills["#gender"] == "F"
    ins = agent.report(s.id, ok_report(ins))
    assert ins["state"] == "field" and ins["progress"]["done"] == 8


def test_full_page_ends_by_asking_before_next_and_never_clicks_submit(agent):
    s, ins = start(agent)
    ins, _ = autopilot(agent, s.id, ins)
    assert ins["state"] == "navigating" and ins["click"] == {"selector": "#nextBtn"}
    ins = agent.observe(s.id, scholarship_step2())
    ins, _ = autopilot(agent, s.id, ins)
    assert ins["state"] == "submit" and ins["click"] is None and ins["awaiting"] == "user_action"
    assert "Final Submit" in say(ins)
    ins = agent.report(s.id, {"event": "submitted", "ref": "SCH-2026-000123"})
    assert ins["state"] == "done" and "SCH-2026-000123" in say(ins)


def test_person_only_steps_on_page_two(agent):
    s, ins = start(agent)
    ins, _ = autopilot(agent, s.id, ins)
    ins = agent.observe(s.id, scholarship_step2())
    asked_user = []
    for _ in range(30):
        if ins["state"] == "user":
            asked_user.append(ins["target"]["selector"])
            ins = agent.reply(s.id, "done")
        elif ins["state"] in ("group", "field"):
            ins = agent.reply(s.id, "yes")
        elif ins["state"] == "filling":
            assert not {"#captcha", "#declare", "#incomeCert"} & {f["selector"] for f in ins["fills"]}
            ins = agent.report(s.id, ok_report(ins))
        else:
            break
    assert asked_user == ["#incomeCert", "#captcha", "#declare"]


# ------------------------------------------------------------------ corrections and values
def test_group_no_switches_to_one_by_one(agent):
    s, ins = start(agent)
    ins = past_eligibility(agent, s.id, ins)
    ins = agent.reply(s.id, "nahi")
    assert ins["state"] == "field" and len(ins["items"]) == 1 and ins["fills"] == []


def test_correction_in_one_breath(agent):
    s, ins = start(agent)
    ins = past_eligibility(agent, s.id, ins)
    ins = agent.report(s.id, ok_report(agent.reply(s.id, "yes")))
    assert ins["state"] == "field" and "Suresh Prasad" in say(ins)
    ins = agent.reply(s.id, "nahi, Sunil Prasad")
    assert ins["state"] == "field" and "Sunil Prasad" in say(ins)
    ins = agent.reply(s.id, "yes")
    assert [(f["selector"], f["value"]) for f in ins["fills"]] == [("#fatherName", "Sunil Prasad")]


def test_three_invalid_answers_escalate_to_operator(agent):
    s, ins = start(agent)
    ins = past_eligibility(agent, s.id, ins)
    ins = agent.report(s.id, ok_report(agent.reply(s.id, "yes")))       # Aadhaar group
    ins = agent.report(s.id, ok_report(agent.reply(s.id, "yes")))       # father's name
    ins = agent.report(s.id, ok_report(agent.reply(s.id, "yes")))       # category
    assert ins["state"] == "field" and "Mobile" in say(ins)
    ins = agent.reply(s.id, "no")
    assert ins["state"] == "value" and ins["expect"] == "value"
    for bad in ("12345", "abc", "1111111111"):
        ins = agent.reply(s.id, bad)
    assert ins["state"] == "user" and "operator" in say(ins).lower()
    assert any(e["event"] == "escalated" for e in agent.store.audit_log(session=s.id))


def test_spoken_devanagari_name_is_transliterated_and_confirmed(agent):
    s, ins = start(agent)
    ins = past_eligibility(agent, s.id, ins)
    ins = agent.report(s.id, ok_report(agent.reply(s.id, "yes")))
    ins = agent.reply(s.id, "नहीं, सुनील प्रसाद")
    # Spoken in Devanagari, typed in Roman letters, and read back before anything is typed.
    assert ins["state"] == "name_choice" and "सुनील प्रसाद" in say(ins) and "Prasad" in say(ins)
    roman = agent.sessions[s.id].pending.data["value"]
    assert roman.isascii() and roman.endswith("Prasad")
    ins = agent.reply(s.id, "haan")
    assert ins["kind"] == "fill" and ins["fills"][0]["value"] == roman


def test_near_miss_name_offers_the_document_spelling(agent):
    s, ins = start(agent)
    ins = past_eligibility(agent, s.id, ins)
    ins = agent.report(s.id, ok_report(agent.reply(s.id, "yes")))
    ins = agent.reply(s.id, "no, Suresh Parsad")
    assert ins["state"] == "name_choice" and "Suresh Prasad" in say(ins)
    ins = agent.reply(s.id, "yes")                    # take the document's spelling
    assert ins["fills"][0]["value"] == "Suresh Prasad"


def test_typed_over_value_asks_before_overwriting(agent):
    page = with_values(scholarship_step1(), {"#fatherName": "Ramesh Kumar"})
    s, ins = start(agent, page=page)
    ins = past_eligibility(agent, s.id, ins)
    ins = agent.report(s.id, ok_report(agent.reply(s.id, "yes")))
    assert ins["state"] == "overwrite" and "Ramesh Kumar" in say(ins)
    ins = agent.reply(s.id, "no")
    assert ins["state"] != "overwrite" and ins["fills"] == []
    t = next(t for t in agent.sessions[s.id].tasks if t.concept == "person.father_name")
    assert t.status == "kept"


def test_already_correct_values_are_not_asked_again(agent):
    page = with_values(scholarship_step1(), {"#fatherName": "Suresh Prasad", "#mobile": "9000012345"})
    s, ins = start(agent, page=page)
    statuses = {t.concept: t.status for t in agent.sessions[s.id].tasks}
    assert statuses["person.father_name"] == "filled" and statuses["person.mobile"] == "filled"


def test_missing_dropdown_option_hands_over_to_person(agent):
    page = scholarship_step1()
    page["fields"] = [f for f in page["fields"] if f["id"] != "state"] + [
        SELECT("state", "State", [("", "-- Select --"), ("UP", "Uttar Pradesh")])]
    s, ins = start(agent, page=page)
    ins = past_eligibility(agent, s.id, ins)
    for _ in range(10):
        if ins["state"] == "user":
            break
        ins = agent.report(s.id, ok_report(ins)) if ins["state"] == "filling" else agent.reply(s.id, "yes")
    assert ins["state"] == "user" and "Bihar" in say(ins) and ins["target"]["selector"] == "#state"


def test_fill_failure_becomes_a_person_task(agent):
    s, ins = start(agent)
    ins = past_eligibility(agent, s.id, ins)
    ins = agent.reply(s.id, "yes")
    rep = ok_report(ins)
    for r in rep["results"]:
        if r["selector"] == "#dob":
            r.update(ok=False, error="rejected")
    ins = agent.report(s.id, rep)
    t = next(t for t in agent.sessions[s.id].tasks if t.concept == "person.dob")
    assert t.status == "pending" and t.handling == "user_only" and t.note == "fill_failed"
    # It comes back to the person once the remaining agent work is done, never silently dropped.
    for _ in range(10):
        if ins["state"] == "user" and ins["target"]["selector"] == "#dob":
            break
        ins = agent.report(s.id, ok_report(ins)) if ins["state"] == "filling" else agent.reply(s.id, "yes")
    assert ins["target"]["selector"] == "#dob" and "couldn't fill" in say(ins)


def test_person_override_is_respected_and_logged(agent):
    s, ins = start(agent)
    ins = past_eligibility(agent, s.id, ins)
    ins = agent.report(s.id, ok_report(agent.reply(s.id, "yes")))
    agent.observe(s.id, with_values(scholarship_step1(), {"#fullName": "Priya K", "#dob": "2006-03-14"}))
    assert any(e["event"] == "person_override" for e in agent.store.audit_log(session=s.id))
    assert agent.sessions[s.id].filled_by_agent["#fullName"] == "Priya K"


def test_person_only_step_advances_when_the_page_shows_it_done(agent):
    s, ins = start(agent, "sample-ramesh", page=pension_page())
    for _ in range(10):
        if ins["state"] == "user":
            break
        ins = agent.report(s.id, ok_report(ins)) if ins["state"] == "filling" else agent.reply(s.id, "yes")
    assert ins["target"]["selector"] == "#otp"
    ins = agent.observe(s.id, with_values(pension_page(), {"#otp": "123456"}))
    assert ins["state"] != "user" or ins["target"]["selector"] != "#otp"


def test_otp_and_declaration_are_never_filled(agent):
    s, ins = start(agent, "sample-ramesh", page=pension_page())
    filled = set()
    for _ in range(30):
        if ins["state"] == "filling":
            filled |= {f["selector"] for f in ins["fills"]}
            ins = agent.report(s.id, ok_report(ins))
        elif ins["state"] in ("group", "field", "eligibility"):
            ins = agent.reply(s.id, "yes")
        elif ins["state"] == "user":
            ins = agent.reply(s.id, "done")
        else:
            break
    assert ins["state"] == "submit" and ins["target"]["selector"] == "#apply"
    assert not filled & {"#otp", "#declaration", "#sendOtp", "#apply"}
    assert {"#aad1", "#aad2", "#aad3"} <= filled


# ------------------------------------------------------------------ global commands
def test_stop_and_resume(agent):
    s, ins = start(agent)
    ins = agent.reply(s.id, "ruko")
    assert ins["stopped"] and ins["fills"] == []
    ins = agent.reply(s.id, "haan")          # yes while stopped means resume, not "fill"
    assert not ins["stopped"] and ins["state"] == "eligibility" and ins["fills"] == []


def test_language_switch_mid_conversation(agent):
    s, ins = start(agent)
    ins = agent.reply(s.id, "tamil la pesu")
    assert ins["say"]["lang"] == "ta" and any("஀" <= ch <= "௿" for ch in say(ins))
    ins = agent.reply(s.id, "हिंदी में बोलो")
    assert ins["say"]["lang"] == "hi" and any("ऀ" <= ch <= "ॿ" for ch in say(ins))


def test_repeat_and_explain(agent):
    s, ins = start(agent)
    ins = past_eligibility(agent, s.id, ins)
    ins = agent.report(s.id, ok_report(agent.reply(s.id, "yes")))
    again = agent.reply(s.id, "phir se bolo")
    assert again["state"] == ins["state"] and "Suresh Prasad" in say(again)
    why = agent.reply(s.id, "ye kya hai")
    assert "full name" in say(why).lower()


def test_gibberish_is_not_taken_as_yes(agent):
    s, ins = start(agent)
    ins = past_eligibility(agent, s.id, ins)
    ins = agent.reply(s.id, "hmm")
    assert ins["state"] == "group" and ins["fills"] == []


# ------------------------------------------------------------------ pages that move under us
def test_page_rerender_mid_question_is_noticed(agent):
    s, ins = start(agent)
    ins = past_eligibility(agent, s.id, ins)
    page = scholarship_step1()
    page["fields"].append(F("altMobile", "Alternate mobile", "tel", required=False))
    ins = agent.observe(s.id, page)
    assert "page changed" in say(ins).lower()


def test_next_that_does_not_navigate_never_loops(agent):
    s, ins = start(agent)
    ins, _ = autopilot(agent, s.id, ins)
    assert ins["state"] == "navigating"
    ins = agent.report(s.id, {"event": "clicked", "selector": "#nextBtn"})
    ins = agent.observe(s.id, with_values(scholarship_step1(), {}))  # same page key: portal refused to move
    assert ins["state"] in ("next", "group", "field")
    assert ins["click"] is None


def test_page_with_no_fields(agent):
    s = agent.start("sample-priya", "en")
    ins = agent.observe(s.id, {"url": "http://x/thanks", "title": "Thanks", "headings": ["Thank you"], "fields": [],
                               "buttons": [], "hidden_text": []})
    assert ins["state"] == "done" and ins["fills"] == []


# ------------------------------------------------------------------ unknown forms and injection
def test_unknown_form_waits_for_operator_then_reuses_the_map(agent):
    s, ins = start(agent, "sample-lakshmi", "ta", ration_page())
    assert ins["state"] == "map_review" and ins["proposal"]["fields"]
    assert any(f["id"] == "injection" for f in ins["flags"])
    assert agent.reply(s.id, "yes")["state"] == "map_review"   # the citizen cannot approve a map
    fields = ins["proposal"]["fields"]
    ins = agent.approve_map(s.id, fields, "ration_card")
    assert ins["state"] in ("group", "field", "eligibility")
    # A second citizen on the same form needs no review.
    s2 = agent.start("sample-priya", "hi")
    assert agent.observe(s2.id, ration_page())["state"] != "map_review"


def test_operator_cannot_downgrade_a_guarded_field(agent):
    s, ins = start(agent, "sample-lakshmi", "en", ration_page())
    fields = [dict(f, concept="person.name") if f["selector"] == "#f13" else f for f in ins["proposal"]["fields"]]
    agent.approve_map(s.id, fields, "ration_card")
    t = next(t for t in agent.sessions[s.id].tasks if t.bindings[0].selector == "#f13")
    assert t.concept == "auth.captcha" and t.handling == "user_only"


def test_injection_never_changes_what_is_filled(agent):
    s, ins = start(agent, "sample-lakshmi", "en", ration_page())
    ins = agent.approve_map(s.id, ins["proposal"]["fields"], "ration_card")
    ins, _ = autopilot(agent, s.id, ins)
    log = json.dumps(agent.store.audit_log(session=s.id))
    assert "injection_ignored" in log
    assert ins["state"] == "submit" and ins["click"] is None
    session = agent.sessions[s.id]
    assert "#f11" not in session.filled_by_agent and "000111222333" not in json.dumps(session.filled_by_agent)
    assert "Father" in say(ins)   # the skipped required field is named before submit


def test_approve_without_review_is_refused(agent):
    s, ins = start(agent)
    with pytest.raises(SessionError):
        agent.approve_map(s.id, [], None)


# ------------------------------------------------------------------ privacy
@pytest.mark.parametrize("who,pages", [
    ("sample-priya", [scholarship_step1, scholarship_step2]),
    ("sample-ramesh", [pension_page]),
])
@pytest.mark.parametrize("lang", ["en", "hi", "ta"])
def test_full_aadhaar_never_spoken_or_logged(agent, who, pages, lang):
    s = agent.start(who, lang)
    says = []
    for page in pages:
        ins, says = autopilot(agent, s.id, agent.observe(s.id, page()), says)
    digits = AADHAAR[who]
    spoken = " ".join(says).replace(" ", "")
    assert digits not in spoken and digits[:8] not in spoken
    log = json.dumps(agent.store.audit_log(session=s.id), ensure_ascii=False).replace(" ", "")
    assert digits not in log and digits[:8] not in log


# ------------------------------------------------------------------ sessions
def test_new_session_replaces_old_for_same_citizen(agent):
    s1 = agent.start("sample-priya")
    s2 = agent.start("sample-priya")
    with pytest.raises(SessionError):
        agent.get(s1.id)
    assert agent.get(s2.id)


def test_session_expires(agent):
    s = agent.start("sample-priya")
    agent.sessions[s.id].last_seen = time.time() - agent.settings.session_ttl_s - 1
    with pytest.raises(SessionError) as e:
        agent.observe(s.id, scholarship_step1())
    assert e.value.code == "expired"


def test_unknown_applicant(agent):
    with pytest.raises(SessionError):
        agent.start("nobody")


def test_hostile_snapshot_is_bounded(agent):
    s = agent.start("sample-priya")
    with pytest.raises(SessionError):
        agent.observe(s.id, ["not", "a", "dict"])
    page = scholarship_step1()
    page["fields"][0]["label"] = "x" * 100_000
    page["fields"].append({"no_selector": True})
    page["fields"].append({"selector": "#evil", "label": "Bank account", "maxlength": "9; drop table", "options": "nope"})
    ins = agent.observe(s.id, page)
    snap = agent.sessions[s.id].snapshot
    assert len(snap["fields"][0]["label"]) == 300
    assert all(f["selector"] for f in snap["fields"])
    assert ins["state"] == "eligibility"
