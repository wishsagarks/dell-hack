import datetime as dt

import pytest

from sahayak import rules
from sahayak.profile import Applicant, Document, build_profile

TODAY = dt.date(2026, 12, 10)


def test_verhoeff():
    assert rules.verhoeff_valid("999900112234")
    assert not rules.verhoeff_valid("999900112235")
    base = "23456789012"
    assert rules.verhoeff_valid(base + rules.verhoeff_digit(base))


@pytest.mark.parametrize("cid,raw,expected,err", [
    ("person.mobile", "+91 90000 12345", "9000012345", None),
    ("person.mobile", "09000012345", "9000012345", None),
    ("person.mobile", "5000012345", None, "invalid_mobile"),
    ("aadhaar.number", "9999 0011 2234", "999900112234", None),
    ("aadhaar.number", "9999 0011 2235", None, "invalid_aadhaar"),
    ("aadhaar.number", "1234 5678 9012", None, "invalid_aadhaar"),  # cannot start with 0 or 1
    ("pan.number", "abcpk1234f", "ABCPK1234F", None),
    ("pan.number", "ABCPK12345", None, "invalid_pan"),
    ("bank.ifsc", "samp0001234", "SAMP0001234", None),
    ("bank.ifsc", "SAMP1001234", None, "invalid_ifsc"),
    ("person.pin", "804403", "804403", None),
    ("person.pin", "004403", None, "invalid_pin"),
    ("bank.account_number", "12345678", None, "invalid_account"),
    ("person.annual_income", "ढाई लाख", 250000, None),
    ("person.annual_income", "lots", None, "invalid_amount"),
    ("education.marks_percentage", "78.5%", 78.5, None),
    ("education.marks_percentage", "101", None, "invalid_percentage"),
    ("person.household_size", "paanch", 5, None),
    ("person.household_size", "0", None, "invalid_household"),
    ("person.email", "a@b.in", "a@b.in", None),
    ("person.email", "not-an-email", None, "invalid_email"),
    ("person.gender", "महिला", "female", None),
    ("person.gender", "unicorn", None, "invalid_option"),
    ("person.name", "मीना कुमारी", "Meena Kumari", None),
    ("person.name", "R2D2", None, "invalid_name"),
    ("person.address", "  ", None, "invalid_text"),
])
def test_normalize(onto, cid, raw, expected, err):
    value, e, _ = rules.normalize(cid, raw, onto, TODAY)
    assert e == err
    assert value == expected


@pytest.mark.parametrize("raw,ok", [
    ("14/03/2006", True), ("14-03-2006", True), ("2006-03-14", True), ("14 March 2006", True), ("14 मार्च 2006", True),
    ("31/02/2006", False), ("11/12/2026", False),  # impossible date; future date
    ("01/01/1900", False),  # more than 120 years ago
])
def test_dates(onto, raw, ok):
    value, err, _ = rules.normalize("person.dob", raw, onto, TODAY)
    assert (err is None) == ok


def test_leap_day_age():
    dob = dt.date(1964, 2, 29)
    assert rules.age_on(dob, dt.date(2024, 2, 28)) == 59
    assert rules.age_on(dob, dt.date(2024, 2, 29)) == 60
    assert rules.age_on(dob, dt.date(2025, 3, 1)) == 61


def test_months_between_boundaries():
    assert rules.months_between(dt.date(2025, 12, 10), TODAY) == 12
    assert rules.months_between(dt.date(2025, 12, 11), TODAY) == 11
    assert rules.months_between(dt.date(2025, 10, 2), TODAY) == 14


def test_date_fill_formats(onto):
    d = dt.date(2006, 3, 14)
    assert rules.fill_text("person.dob", d, {"type": "date"}, onto) == "2006-03-14"
    assert rules.fill_text("person.dob", d, {"type": "text", "placeholder": "DD-MM-YYYY"}, onto) == "14-03-2006"
    assert rules.fill_text("person.dob", d, {"type": "text"}, onto) == "14/03/2006"


def test_uppercase_name_field(onto):
    assert rules.fill_text("person.name", "Ramesh Yadav", {"type": "text", "pattern": "[A-Z ]+"}, onto) == "RAMESH YADAV"


def test_match_option_bilingual_and_codes(onto):
    opts = [{"value": "", "text": "चुनें / Select"}, {"value": "04", "text": "बिहार / Bihar"}, {"value": "23", "text": "तमिलनाडु / Tamil Nadu"}]
    assert rules.match_option("person.state", "bihar", opts, onto)["value"] == "04"
    gender = [{"value": "1", "text": "महिला"}, {"value": "2", "text": "पुरुष"}]
    assert rules.match_option("person.gender", "female", gender, onto)["value"] == "1"
    assert rules.match_option("person.gender", "transgender", gender, onto) is None


def test_check_field_constraints():
    assert rules.check_field("123456789", {"maxlength": 6})[0] == "too_long"
    assert rules.check_field("abc", {"pattern": "[0-9]+"})[0] == "invalid_value_pattern"
    assert rules.check_field("123", {"pattern": "[0-9]+", "maxlength": 5})[0] is None
    assert rules.check_field("x", {"pattern": "[unclosed"})[0] is None  # a broken page pattern never blocks


def test_display_masks_sensitive_values(onto):
    assert rules.display("aadhaar.number", "999900112234", onto, "en") == "XXXX XXXX 2234"
    spoken = rules.display("aadhaar.number", "999900112234", onto, "hi", speech=True)
    assert "2 2 3 4" in spoken and "9999" not in spoken
    assert "678901" not in rules.display("bank.account_number", "3012345678901", onto, "en", speech=True)


def _profile(onto, docs, contact=None):
    return build_profile(Applicant("Test", documents=docs, contact=contact or {}), onto, TODAY)


def test_eligibility_boundaries(onto):
    # Exactly 60 today: eligible for pension. Income exactly at the limit: eligible.
    p = _profile(onto, [Document("aadhaar", {"person.name": "Asha Devi", "person.dob": "10/12/1966"}),
                        Document("income_certificate", {"person.annual_income": "100000"}, issued_on="01/11/2026")])
    assert not [f for f in rules.eligibility("old_age_pension", p, onto, TODAY) if f.severity == "error"]
    p2 = _profile(onto, [Document("aadhaar", {"person.name": "Asha Devi", "person.dob": "11/12/1966"})])
    ids = {f.id for f in rules.eligibility("old_age_pension", p2, onto, TODAY)}
    assert "ineligible:age_min" in ids and "unknown:income_limit" in ids


def test_document_checks(onto):
    p = _profile(onto, [Document("aadhaar", {"person.name": "A B"}),
                        Document("income_certificate", {"person.annual_income": "1000"}, issued_on="09/12/2025")])
    ids = {f.id for f in rules.document_checks("scholarship", p, onto, TODAY)}
    assert ids == {"expired:income_certificate", "missing:marksheet", "missing:bank_passbook"}


def test_consistency_flags(onto):
    p = _profile(onto, [
        Document("aadhaar", {"person.name": "Ramesh Prasad Yadav"}),
        Document("bank_passbook", {"bank.holder_name": "Ramesh P Yadav"}),
        Document("income_certificate", {"doc.name": "Rameesh Prasad Yadav", "person.father_name": "Ram Yadav"}),
        Document("marksheet", {"doc.name": "Ramesh Prasad Yadav", "person.father_name": "Shyam Yadav"}),
    ])
    flags = {f.id: f for f in rules.consistency(p, onto)}
    assert flags["name:bank_passbook"].key == "name_initials" and flags["name:bank_passbook"].severity == "warning"
    assert flags["name:income_certificate"].key == "name_spelling" and flags["name:income_certificate"].severity == "error"
    assert "conflict:person.father_name:marksheet" in flags


def test_invalid_document_values_are_flagged_not_used(onto):
    p = _profile(onto, [Document("aadhaar", {"person.name": "A B", "aadhaar.number": "1111 2222 3333"})])
    assert p.get("aadhaar.number") is None
    assert any(f.key == "invalid_aadhaar" for f in p.invalid)


def test_flag_render_localised(onto):
    f = rules.Flag("ineligible:income_limit", "error", "income_over", {"value": 300000, "limit": 250000}, "person.annual_income")
    assert "3 लाख रुपये" in f.render(onto, "hi") and "2 லட்சம் 50 ஆயிரம்" in f.render(onto, "ta")


def test_certificate_expiry_is_calendar_exact(onto):
    def flags(issued):
        p = _profile(onto, [Document("income_certificate", {"person.annual_income": "1000"}, issued_on=issued)])
        return [f for f in rules.document_checks("scholarship", p, onto, TODAY) if f.id.startswith("expired")]
    assert flags("10/12/2025") == []          # exactly 12 months: still valid
    exp = flags("09/12/2025")                 # 12 months and a day: expired
    assert exp and exp[0].params["months"] == 12   # spoken as "more than 12 months old"
    assert rules.add_months(dt.date(2025, 1, 31), 1) == dt.date(2025, 2, 28)
