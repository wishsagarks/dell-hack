"""Grounding: known maps, self-healing, guards, and proposals for forms Sahayak has never seen."""
import copy

from conftest import F, pension_page, ration_page, scholarship_step1, scholarship_step2

from sahayak.mapper import Mapper


def concepts(bindings):
    return {b.selector: b.concept for b in bindings}


def test_known_screens_match_by_path(onto):
    m = Mapper(onto)
    assert m.match(scholarship_step1()).id == "applicant"
    assert m.match(scholarship_step2()).id == "academic_bank"
    assert m.match(pension_page()).service == "old_age_pension"
    assert m.match(ration_page()) is None  # never seen: needs a proposal


def test_resolve_binds_every_mapped_field(onto):
    m = Mapper(onto)
    snap = scholarship_step1()
    bindings, missing = m.resolve(m.match(snap), snap)
    c = concepts(bindings)
    assert missing == []
    assert c["#fullName"] == "person.name" and c["#aadhaar"] == "aadhaar.number" and c["#state"] == "person.state"


def test_self_heal_when_portal_renames_a_field(onto):
    """The portal shipped a new build and #mobile became #txtMob: find it by meaning, not by selector."""
    m = Mapper(onto)
    snap = scholarship_step1()
    f = next(f for f in snap["fields"] if f["id"] == "mobile")
    f.update(id="txtMob", name="txtMob", selector="#txtMob", key="#txtMob")
    bindings, missing = m.resolve(m.match(snap), snap)
    healed = [b for b in bindings if b.source == "healed"]
    assert missing == []
    assert [(b.selector, b.concept) for b in healed] == [("#txtMob", "person.mobile")]


def test_missing_field_is_reported_not_guessed(onto):
    m = Mapper(onto)
    snap = scholarship_step1()
    snap["fields"] = [f for f in snap["fields"] if f["id"] != "pin"]
    _, missing = m.resolve(m.match(snap), snap)
    assert missing == ["person.pin"]


def test_guards_added_even_if_map_forgets_them(onto):
    m = Mapper(onto)
    snap = scholarship_step2()
    screen = copy.deepcopy(m.match(snap))
    screen.fields = [f for f in screen.fields if f["concept"] not in ("auth.captcha", "consent.declaration", "upload.document")]
    c = concepts(m.resolve(screen, snap)[0])
    assert c["#captcha"] == "auth.captcha"
    assert c["#declare"] == "consent.declaration"
    assert c["#incomeCert"] == "upload.document"


def test_split_aadhaar_boxes_get_slices(onto):
    m = Mapper(onto)
    snap = pension_page()
    bindings, _ = m.resolve(m.match(snap), snap)
    slices = {b.selector: b.slice for b in bindings if b.concept == "aadhaar.number"}
    assert slices == {"#aad1": (0, 4), "#aad2": (4, 8), "#aad3": (8, 12)}


def test_proposal_for_unseen_hindi_form(onto):
    p = Mapper(onto).propose(ration_page())
    got = {f["selector"]: f["concept"] for f in p["fields"]}
    assert got["#f1"] == "person.name"
    assert got["#f2"] == "person.father_name"     # "father's" must not be read as the applicant's own name
    assert got["#f4"] == "person.gender"
    assert got["#f6"] == "aadhaar.number"
    assert got["#f9"] == "person.household_size"
    assert got["#f10"] == "person.annual_income"
    assert got["#f13"] == "auth.captcha" and got["#f14"] == "consent.declaration"
    assert "#f11" not in got                       # the hidden field is never offered
    assert [u["selector"] for u in p["unresolved"]] == ["#f12"]  # "Remarks" has no meaning to guess
    assert p["service"] == "ration_card"
    risks = {b["selector"]: b["risk"] for b in p["buttons"]}
    assert risks == {"#b1": "never", "#b2": "user_only"}


def test_proposal_never_suggests_person_only_concepts_from_text(onto):
    """Even a label that mentions an OTP-like word must come out as a guard, never as an agent field."""
    snap = {"url": "http://x/new", "title": "", "headings": [], "buttons": [], "hidden_text": [],
            "fields": [F("p1", "Password", "password"), F("p2", "Enter OTP"), F("p3", "Upload photo", "file")]}
    got = {f["selector"]: (f["concept"], f["source"]) for f in Mapper(onto).propose(snap)["fields"]}
    assert got == {"#p1": ("auth.password", "guard"), "#p2": ("auth.otp", "guard"), "#p3": ("upload.document", "guard")}


def test_llm_fallback_only_accepts_known_concepts(onto):
    class FakeLLM:
        def __init__(self):
            self.calls = []

        def suggest_concept(self, label, allowed):
            self.calls.append(label)
            assert "auth.otp" not in allowed and "auth.password" not in allowed
            return "person.district" if "zila" in label.lower() else None

    snap = {"url": "http://x/new", "title": "", "headings": [], "buttons": [], "hidden_text": [],
            "fields": [F("z1", "Zila"), F("z2", "Remarks")]}
    llm = FakeLLM()
    p = Mapper(onto).propose(snap, llm=llm)
    got = {f["selector"]: (f["concept"], f["source"]) for f in p["fields"]}
    assert got == {"#z1": ("person.district", "llm")}
    assert [u["selector"] for u in p["unresolved"]] == ["#z2"]


def test_learned_map_is_reused(onto):
    m = Mapper(onto)
    snap = ration_page()
    p = m.propose(snap)
    learned = m.learned_map(snap, p["fields"], p["buttons"], p["service"])
    m.add_map(learned, learned=True)
    screen = m.match(snap)
    assert screen is not None and screen.learned and screen.service == "ration_card"
    # The same form with one extra optional box still matches (signature similarity), a different form does not.
    snap2 = ration_page()
    snap2["fields"].append(F("f15", "Email"))
    assert m.match(snap2) is not None
    other = scholarship_step1()
    other["url"] = snap["url"]
    assert m.match(other) is None


def test_unknown_concept_in_map_is_rejected(onto):
    import pytest
    with pytest.raises(ValueError):
        Mapper(onto).add_map({"portal": "bad", "screens": [{"id": "s", "match": {"path": "/x"},
                                                           "fields": [{"selector": "#a", "concept": "person.shoe_size"}]}]})
