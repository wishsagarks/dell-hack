import pytest

from sahayak.language.intent import parse
from sahayak.language.numbers import format_inr, normalize_digits, parse_amount, parse_small_int, speak_amount
from sahayak.language.translit import name_match, phonetic_key, script_of, to_roman


@pytest.mark.parametrize("native,roman", [
    ("मीना कुमारी", "Meena Kumari"), ("रमेश प्रसाद यादव", "Ramesh Prasad Yadav"), ("कमला", "Kamla"),
    ("लक्ष्मी", "Lakshmi"), ("राजेंद्र", "Rajendra"), ("संजय", "Sanjay"), ("अंजलि", "Anjali"),
    ("முருகன்", "Murugan"), ("லட்சுமி சுந்தரம்", "Lakshmi Sundaram"), ("செல்வி", "Selvi"), ("வசந்த்", "Vasanth"),
    ("Priya Kumari", "Priya Kumari"),
])
def test_transliteration(native, roman):
    assert to_roman(native) == roman


@pytest.mark.parametrize("ref,other,kind", [
    ("Priya Kumari", "Priya Kumari", "exact"),
    ("Priya Kumari", "PRIYA  KUMARI", "format"),
    ("Sunita Devi", "Smt. Sunita Devi", "format"),
    ("Ramesh Prasad Yadav", "Ramesh P Yadav", "initials"),
    ("Sunita Devi", "Suneeta Devi", "spelling"),
    ("Lakshmi Sundaram", "Latchumi Sundaram", "spelling"),
    ("Lakshmi Sundaram", "லட்சுமி சுந்தரம்", "spelling"),
    ("Priya Kumari", "Pooja Kumari", "different"),
    ("Ramesh Yadav", "Suresh Yadav", "different"),
])
def test_name_match(ref, other, kind):
    assert name_match(ref, other) == kind


def test_phonetic_key_and_script():
    assert phonetic_key("Suneeta") == phonetic_key("Sunita")
    assert script_of("मीना") == "deva" and script_of("முருகன்") == "taml" and script_of("Meena") == "latn"


@pytest.mark.parametrize("text,value", [
    ("250000", 250000), ("2,50,000", 250000), ("₹2.5 lakh", 250000), ("2 lakh 50 thousand", 250000),
    ("ढाई लाख", 250000), ("डेढ़ लाख", 150000), ("साढ़े 3 लाख", 350000), ("सवा 2 लाख", 225000),
    ("2 லட்சம் 50 ஆயிரம்", 250000), ("do lakh", 200000), ("१५००००", 150000), ("Rs. 72,000 only", 72000),
    ("1 crore", 10_000_000), ("abc", None), ("", None), ("lakh lakh banana", None),
])
def test_parse_amount(text, value):
    assert parse_amount(text) == value


def test_speak_and_format_amount():
    assert speak_amount(250000, "en") == "2 lakh 50 thousand rupees"
    assert speak_amount(250000, "hi") == "2 लाख 50 हज़ार रुपये"
    assert speak_amount(96000, "ta") == "96 ஆயிரம் ரூபாய்"
    assert speak_amount(12345678, "en") == "1 crore 23 lakh 45 thousand 678 rupees"
    assert format_inr(1234567) == "₹12,34,567" and format_inr(999) == "₹999"


def test_small_numbers_and_digits():
    assert parse_small_int("paanch") == 5 and parse_small_int("ஐந்து") == 5 and parse_small_int("4 log") == 4
    assert normalize_digits("௧௨३४") == "1234"


@pytest.mark.parametrize("text,kind,value", [
    ("haan", "yes", None), ("हाँ जी", "yes", None), ("ठीक है", "yes", None), ("சரி", "yes", None), ("ok", "yes", None),
    ("theek nahi hai", "no", None), ("नहीं", "no", None), ("இல்லை", "no", None),
    ("nahi, naam Meena Kumari hai", "no", "Meena Kumari"), ("no it's 9876543210", "no", "9876543210"),
    ("दोबारा", "repeat", None), ("phir se", "repeat", None), ("மீண்டும்", "repeat", None),
    ("ye kya hai", "explain", None), ("இது என்ன", "explain", None),
    ("chhodo", "skip", None), ("ruko", "stop", None), ("aage badho", "resume", None),
    ("ho gaya", "done", None), ("முடிந்தது", "done", None),
    ("2 lakh", "value", "2 lakh"), ("haan 2 lakh", "value", "2 lakh"), ("मेरा नाम सुनीता है", "value", "सुनीता"),
    ("", "empty", None),
])
def test_intent(text, kind, value):
    it = parse(text)
    assert it.kind == kind
    if value is not None:
        assert it.value == value


@pytest.mark.parametrize("text,lang", [("hindi mein bolo", "hi"), ("தமிழ்", "ta"), ("switch to english", "en"), ("Tamil la pesu", "ta")])
def test_language_switch(text, lang):
    it = parse(text)
    assert it.kind == "switch_lang" and it.lang == lang


def test_language_word_inside_value_is_not_a_switch():
    # "Hindi teacher" is an answer, not a request to switch language.
    assert parse("Hindi teacher").kind == "value"
    assert parse("Tamil Selvi").kind == "value"
