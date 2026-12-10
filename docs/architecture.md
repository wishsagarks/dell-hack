# Sahayak: Architecture

Sahayak is a screen-aware, voice-first agent that guides a person through **any** Indian government form in their own language. Its knowledge comes from a semantic citizen-services ontology. It runs entirely on a local Dell Pro Precision with GB10, and the person stays in control throughout.

This document describes the system **as built**. Read it in the order a request travels:

1. [User journeys](#1-user-journeys)
2. [System overview](#2-system-overview)
3. [Knowledge layer (data)](#3-knowledge-layer)
4. [Algorithms](#4-algorithms)
5. [The agent: states and decisions](#5-the-agent)
6. [API](#6-api)
7. [End-user experience (overlay, console, extension)](#7-end-user-experience)
8. [Safety, privacy and threat model](#8-safety-privacy-and-threat-model)
9. [Storage, audit and observability](#9-storage-audit-and-observability)
10. [Local models on GB10](#10-local-models-on-gb10)
11. [Configuration and deployment](#11-configuration-and-deployment)
12. [Testing](#12-testing)
13. [Extending Sahayak](#13-extending-sahayak)
14. [Design decisions](#14-design-decisions)
15. [Risks](#15-risks)

[`PLAN.md`](../PLAN.md) at the repo root tracks status and next steps. [`edge-cases.md`](edge-cases.md) lists every edge case and the test that covers it.

**Inspiration:** screen-aware desktop assistants (such as Clicky) that see the screen, talk to the user and point at what to click. Sahayak adds a semantic ontology that makes one agent work across many portals, fixed eligibility and document rules, and an Indian-language skills layer in the style of Sarvam's tools, running locally.

---

## 1. User journeys

Four kinds of people touch Sahayak.

| Who | Where | Goal |
|---|---|---|
| **Citizen** (e.g. Priya, 20, Hindi speaker) | Sits beside the operator; hears and sees the overlay | Get the application right, understand what is filed, stay in control |
| **Operator** (Meena, a Common Service Centre (CSC) operator near Gaya) | Operator console + browser | Serve more people, fewer rejections, no retyping |
| **Maintainer** (developer, state IT team) | YAML files, API | Add portals, services, languages |
| **Judge / reviewer** | Demo | Understand the value in 60 seconds |

### 1a. Citizen and operator, end to end

```
Operator console                      Portal tab + overlay                         Server (GB10)
────────────────                      ─────────────────────                         ─────────────
1. pick / add citizen
2. add documents (typed, or photo ──────────────────────────────────────────────►  VLM reads photo (optional)
   read by the local vision model)                                                   → fields for operator to check
3. see facts, sources, eligibility ◄─────────────────────────────────────────────  preview: rules + flags
4. click a service ───► opens portal with ?sahayak_session=…  ─────────────────►  POST /api/sessions
                                      5. overlay snapshots the page  ───────────►  observe: sanitize → match map
                                                                                     → checks → plan → instruction
                                      6. greeting + warnings spoken ◄───────────
                                      7. pointer glides, rings boxes,
                                         reads a group back
                       citizen: "haan" ─► reply ─────────────────────────────────►  intent=yes → fill instruction
                                      8. overlay types values, verifies ────────►  report filled → next step
                                      9. OTP / CAPTCHA / upload / declaration:
                                         "please do this yourself"; person acts
                                         → page change observed  ───────────────►  person task done → advance
                                     10. "Shall I go to the next page?" "haan"  ─►  click instruction (Next only)
                                     11. last page: "press Final Submit yourself"
                                         person presses Submit ─────────────────►  report submitted (reference)
                                     12. "Submitted. Note your reference…"
13. audit log: who confirmed what, from which document (Aadhaar masked)
```

### 1b. A form Sahayak has never seen

1. The overlay sends a snapshot. No portal map matches, so the mapper **proposes** a concept for each box, scored against the ontology. Guards are applied first, and a local LLM is asked about the leftovers if one is configured.
2. The overlay shows the proposal as a review table to the **operator**. The citizen cannot approve it: replying "yes" in this state does nothing.
3. The operator corrects or approves. Guarded fields cannot be downgraded: a CAPTCHA box stays person-only even if someone maps it to "name".
4. The map is saved as a **learned map**. It is reused for every later citizen and survives restarts.
5. The conversation continues as for a known form.

### 1c. Maintainer

- **New portal:** write `sahayak/data/portals/<portal>.yaml`, or approve a proposal once in the UI.
- **New service:** add eligibility rules and required documents to `services.yaml`, and its message ids to `phrases.yaml`.
- **New language:** add labels, explanations and synonyms in `ontology.yaml`, phrases in `phrases.yaml`, and the code to `SUPPORTED_LANGS` (details in section 13). With a local LLM configured, other languages are translated at runtime.
- Integrity is checked at start-up: an unknown concept, document, enum or message stops the server (`Ontology._check`, `Mapper.add_map`).

### 1d. What the citizen experiences

- Hears their own language, in plain words, with any field explained on request ("ye kya hai").
- Hears personal numbers only as "ending in 2 2 3 4".
- Is asked once per document ("From your Aadhaar card, I will fill: name…, date of birth…. Shall I fill these?"), not once per box.
- Is never surprised:
  - nothing is typed before a yes;
  - nothing is overwritten without asking;
  - the agent never presses Submit;
  - an edit the person makes is never overwritten.
- Can say stop, repeat, explain, skip or "switch to Tamil" at any moment.

---

## 2. System overview

```
┌──────────── CSC computer (any browser) ─────────────┐        ┌──────────────── Dell Pro Precision GB10 ────────────────┐
│                                                      │  LAN   │  FastAPI app  (sahayak/main.py)                          │
│  Portal page (practice portal or real portal)        │ HTTP   │   ├─ token guard, CORS, input models (pydantic)          │
│   └─ overlay  web/overlay/sahayak.js (shadow DOM)    │◄──────►│   ├─ Agent  (agent.py)  conversation state machine       │
│        • snapshot: fields, labels, buttons,          │  JSON  │   │    ├─ Mapper   (mapper.py)   page → concepts          │
│          headings, hidden text                       │        │   │    ├─ Rules    (rules.py)    formats, eligibility     │
│        • pointer, rings, captions, quick replies     │        │   │    ├─ Profile  (profile.py)  facts with sources       │
│        • speechSynthesis (on device)                 │        │   │    ├─ Safety   (safety.py)   guards, injection        │
│        • fills only what an instruction lists        │        │   │    └─ Language (language/)   intent, translit, ₹     │
│   (loaded by <script> on practice portals,           │        │   ├─ Ontology (ontology.py) + data/*.yaml                │
│    or by the Chrome extension on real portals)       │        │   ├─ Store    (store.py)  SQLite: citizens, maps, audit  │
│                                                      │        │   └─ Providers (providers.py) → local models only        │
│  Operator console  web/console/                      │        │          LLM · VLM · STT  (egress guard)                 │
└──────────────────────────────────────────────────────┘        └──────────────────────────────────────────────────────────┘
```

| Layer | Files | Lines (approx.) |
|---|---|---|
| Knowledge (data) | `sahayak/data/ontology.yaml`, `services.yaml`, `phrases.yaml`, `portals/*.yaml`, `samples.json` | 900 |
| Core logic | `agent.py`, `mapper.py`, `rules.py`, `profile.py`, `safety.py`, `ontology.py` | 1,900 |
| Language skills | `language/intent.py`, `translit.py`, `numbers.py` | 600 |
| Infrastructure | `main.py`, `store.py`, `providers.py`, `config.py` | 600 |
| Front end | `web/overlay/sahayak.js`, `web/console/*`, `web/portals/*`, `extension/` | 1,300 |
| Tests | `tests/*.py`, `tests/e2e/demo.mjs` | 1,350 |

The stack:
- **Back end:** Python 3.11+ (developed on 3.13), FastAPI, pydantic v2, PyYAML, httpx, SQLite.
- **Front end:** plain JavaScript, with no build step.

---

## 3. Knowledge layer

The knowledge is **data, not code**. Every concept, rule, sentence and portal is a YAML entry.

### 3a. Ontology (`sahayak/data/ontology.yaml`)

**Concepts** (25). Each concept has:
- `type`: text, date, enum, money, number or id;
- `format`: name, past_date, mobile, aadhaar, pan, ifsc, pin, account_number, amount, percentage, household_size, email, address and so on;
- `handling` (table below);
- `labels`, `explain` and `synonyms` in en/hi/ta;
- an optional `enum`;
- `avoid` words: terms that lower a match, such as "father" for `person.name`.

| Handling | Meaning | Concepts |
|---|---|---|
| `agent` | Sahayak may fill after a yes | name, father's name, DOB, gender, mobile, email, category, address, district, state, PIN, annual income, household size, IFSC, account holder, marks %, institution |
| `sensitive` | May fill after a yes; spoken and logged masked | Aadhaar number, PAN, bank account number |
| `user_only` | The person does it; Sahayak points and waits | OTP, CAPTCHA, consent/declaration, document upload |
| `never` | Never typed into; Sahayak only tells the person | password |

**Enums**: gender, category (GEN/OBC/SC/ST/EWS), and 36 states and union territories, each with labels and synonyms in three languages.

**Documents** (8), in **trust order**: aadhaar → income_certificate → bank_passbook → marksheet → caste_certificate → ration_card → pan_card → contact. Each document lists the concepts it `provides`. When two documents disagree, the more trusted one is used for filling, and the disagreement becomes a flag.

The core chain is **Field → Concept → Document → Rule.** A box labelled "Applicant Name (as per Aadhaar)" becomes `person.name`. The value comes from the Aadhaar card, and the name-consistency rules apply. This holds on every portal.

### 3b. Services (`services.yaml`)

| Service | Eligibility | Required documents |
|---|---|---|
| scholarship | age 15–35; income ≤ ₹2,50,000; marks ≥ 50% | Aadhaar, income certificate ≤ 12 months old, marksheet, bank passbook |
| old_age_pension | age ≥ 60; income ≤ ₹1,00,000 | Aadhaar, bank passbook, income certificate ≤ 12 months old |
| ration_card | income ≤ ₹3,00,000 | Aadhaar, income certificate ≤ 12 months old |
| unknown | none | none |

Each rule is `{concept, op (gte/lte/gt/lt/eq), value, message}`, and `person.age` is derived from the date of birth. The values are illustrative and are **not** official scheme rules.

### 3c. Phrases (`phrases.yaml`)

All 73 things Sahayak says, in en/hi/ta, with `{placeholders}`. A missing placeholder renders as `{name}` instead of crashing (`_SafeDict`). Hindi avoids gendered possessives ("आपके मार्कशीट"). Tamil uses "{doc} ஆவணத்தில்" instead of fragile case suffixes.

### 3d. Portal maps (`portals/*.yaml`, plus learned maps in SQLite)

```yaml
portal: practice-scholarship
service: scholarship
screens:
  - id: applicant
    match: {path: "/portals/scholarship/step1.html"}        # or path_contains / heading_contains / signature
    fields:
      - {selector: "#fullName", concept: person.name}
      - {selector: "#aad1", concept: aadhaar.number, slice: [0, 4]}   # split boxes
    actions:
      - {selector: "#nextBtn", kind: next, risk: low}
      - {selector: "#resetBtn", kind: danger, risk: never}
```

A map never says where a value comes from: the ontology decides that. A learned map matches by exact path plus a field **signature** (Jaccard similarity of visible field keys ≥ 0.6).

### 3e. Sample citizens (`samples.json`)

The three citizens are fictional. Their Aadhaar numbers start with 9999 and pass the Verhoeff check; their bank codes use the made-up prefix `SAMP`.

| Citizen | Language | Built-in situations |
|---|---|---|
| Priya Kumari | hi | Income certificate expired; OBC; scholarship |
| Ramesh Prasad Yadav | hi | Born 1959; passbook name with an initial ("Ramesh P Yadav"); pension |
| Lakshmi Sundaram | ta | Tamil Nadu; income certificate spelled "Latchumi"; no father's name on file; ration card (unseen form) |

---

## 4. Algorithms

### 4a. Profile building (`profile.build_profile`)

1. Sort the citizen's documents by trust order, then add contact details last.
2. For each `(concept, raw)` a document claims, keep it only if that document type `provides` the concept. This stops an Aadhaar card from claiming an IFSC code.
3. Normalise each value with `rules.normalize`. An invalid value (bad checksum, a date of birth in the future) becomes an `invalid:*` **flag** and is never used.
4. The first valid value wins (`facts`). Every valid value is also kept in `all_facts` for consistency checks. Each fact records its source document.

### 4b. Normalisation and validation (`rules.normalize`)

Devanagari and Tamil digits are converted first (`normalize_digits`).

| Format | Accepts | Rejects |
|---|---|---|
| name | Roman, or Devanagari/Tamil (transliterated) | digits, symbols |
| past_date | 14/03/2006, 14-3-2006, 2006-03-14, "14 March 2006", "14 मार्च 2006", Tamil month names (day first) | future dates, more than 120 years ago |
| mobile | +91 / 0091 / 0 prefixes, spaces, dashes | not starting with 6–9, not 10 digits |
| aadhaar | spaces or dashes | not 12 digits, first digit 0 or 1, **Verhoeff checksum** failure |
| pan, ifsc, pin, account | standard Indian formats, upper-cased | anything else |
| amount | "250000", "2,50,000", "₹2.5 lakh", "2 lakh 50 hazaar", "ढाई लाख", "साढ़े 3 लाख", "2 லட்சம் 50 ஆயிரம்" | any unknown word (it refuses to guess) |
| household_size | digits or number words (en/hi/ta), 1–30 | anything else |
| address, place, free text | up to 300 characters, whitespace collapsed | longer text |

### 4c. Spoken amounts (`language/numbers.py`)

`parse_amount` reads left to right, keeping a running total:
- A number or number word sets `current`.
- A multiplier adds `current × multiplier` to the total: hazaar/हज़ार/ஆயிரம் = 10³, lakh/लाख/லட்சம் = 10⁵, crore = 10⁷.
- Fraction words (ढाई = 2.5, डेढ़ = 1.5) set `current`.
- Modifiers adjust the next number: साढ़े +0.5, सवा +0.25, पौने −0.25.
- An unknown word returns `None`. Sahayak never guesses an amount.

`speak_amount` reads the value back the Indian way ("2 lakh 50 thousand rupees", "2 लाख 50 हज़ार रुपये"), and `format_inr` writes ₹2,50,000.

### 4d. Transliteration (`language/translit.py`)

**Devanagari to Roman** uses a table of consonants and vowel signs, including nukta forms, with **schwa deletion**: the inherent "a" is dropped at the end of a word, except after a conjunct (राजेंद्र → Rajendra). Anusvara and chandrabindu become a nasal.

**Tamil to Roman.** Tamil writes one letter for k/g, t/d and ch/s, so a **voicing rule** applies: between vowels or after a nasal, k→g, t→d, th→d, ch→s (முருகன் → Murugan). Three more rules:
- the Sanskrit cluster ட்ச → ksh (லட்சுமி → Lakshmi);
- an initial ch → s (சுந்தரம் → Sundaram);
- ந்த before a vowel → nd, while a final -nth stays (Vasanth).

`_name_style` then applies common name conventions and title case.

Long vowels come out as "ee" and "oo" (सुनील → "Suneel"). That is why every transliterated name is **read back for confirmation** and never typed silently.

### 4e. Name matching (`translit.name_match`)

Compares a name with the reference (Aadhaar) name. Honorifics (Shri, Smt, Km…), case, dots and spacing are removed first.

| Result | Test | Example |
|---|---|---|
| exact | identical | |
| format | same tokens after normalising | "PRIYA KUMARI" / "Priya Kumari" |
| initials | same number of parts; every part equal to the reference or its initial | "Ramesh P Yadav" |
| spelling | every part phonetically ≥ 0.8 similar, or the whole name ≥ 0.88 | "Latchumi Sundaram" / "Lakshmi Sundaram" |
| different | otherwise | |

The **phonetic key** folds common Indian spelling variation:
- ksh and tch → x;
- aa → a, ee → i, oo → u;
- sh → s, th → t, dh → d, ph → f, w → v;
- voiced → voiceless (g→k, d→t, b→p);
- drop h, collapse doubled letters, and drop a final "a".

Similarity is `difflib.SequenceMatcher` on the two keys.

### 4f. Intent parsing (`language/intent.py`)

Replies are short and code-mixed, so parsing is deterministic and ordered:

1. **Normalise**: NFC, lower case, strip punctuation (including । and ॥). An empty reply returns `empty`.
2. **Language switch**: a language word plus only cue words ("tamil la pesu", "हिंदी में बोलो", "switch to english"). A language word inside content ("Hindi teacher", "Tamil Selvi") is a value.
3. **Filler words only** ("hmm", "ji", "uh") return `empty`: a sound, not an answer.
4. **Whole-reply commands**, checked three ways:
   - on the raw text;
   - without filler words;
   - without speech verbs (bolo, batao, sollunga…).

   The order is stop, resume, done, explain, repeat, skip, back, yes-phrase. So "ye kya hai" is explain and "phir se bolo" is repeat.
5. **No wins over yes.** "theek nahi hai" is a no. A no followed by content is a **correction with a value**: "nahi, Sunil Prasad" → `no(value="Sunil Prasad")`.
6. If every token is a yes word, the result is `yes` ("haan ji", "ஆமா", "ok").
7. A leading yes plus content is a `value` ("haan, 2 lakh"). Anything else is also a `value`, cleaned of prefixes ("mera naam…", "என் பெயர்…") and suffixes ("…hai", "…தான்").

### 4g. Screen grounding (`mapper.py`)

**Match a known screen** by path, path fragment, heading or field signature. The last matching screen wins, so learned maps override built-in ones.

**Resolve bindings:**
1. Find each mapped selector in the snapshot, by selector, id or `[name=…]`.
2. **Self-heal** any missing selector: score every unbound, unguarded field for that concept and take the best one if it scores ≥ 0.6. The binding is marked `healed`, and a `layout_changed` event is audited.
3. **Defence in depth**: any unbound field that a guard recognises (OTP, CAPTCHA, password, upload, declaration) is added as a person-only binding, even if the map forgot it.
4. Return the bindings in page order.

**Score a field against concepts** (`score_concepts`). Each signal is scored against every concept's synonyms and labels in all languages, and the best score per concept is kept:

| Signal | Weight |
|---|---|
| visible label | 1.0 |
| aria-label | 0.95 |
| `autocomplete` attribute (bday, tel, postal-code…) | 0.95, direct |
| name and id (camelCase and underscores split; abbreviations such as dob, accno, ifsccode and hof expanded) | 0.8 |
| placeholder | 0.75 |

- **Match strength:** an exact match scores 1.0. A synonym contained in the text scores `0.55 + 0.4 × len(synonym) / len(text)`, so longer, more specific synonyms win.
- **Avoid words:** an avoid word that is in the text but not in the matched synonym multiplies the score by 0.25. So "Father's name" does not match the applicant's own name.
- **Type hints:**
  - a date field gives +0.15 to date concepts and −0.2 to the rest;
  - a tel field gives +0.15 to mobile;
  - maxlength 12, 6, 10 or 11 gives +0.1 to Aadhaar, PIN, mobile or IFSC respectively.
- **Option lists:** if at least 60% of a dropdown's options match an enum (states, genders, categories), that concept scores 0.9. This works even with codes or Hindi-only option text.

**Propose for an unseen form** (`propose`):
1. Skip hidden fields.
2. Apply guards first.
3. Bind the best agent or sensitive concept if it scores ≥ 0.55 (`PROPOSE_THRESHOLD`), keeping the next three as alternatives for the review UI.
4. Send any leftovers to the local LLM, if one is configured. Its answer must be one of the allowed concept ids, and person-only concepts are never on that list.
5. Detect split Aadhaar boxes: boxes whose maxlengths add up to 12 get slices.
6. Classify the buttons, and guess the service from the title and headings.

### 4h. Rules over the profile (`rules.py`)

- **Eligibility**: each of the service's rules runs over the profile. A missing value gives an `unknown:*` warning; a failed rule gives an `ineligible:*` error.
- **Documents**: a missing document is an error. A certificate is **expired** when `today > issued_on + N calendar months`. Months are calendar-exact (31 Jan + 1 month = 28 or 29 Feb). The message says "more than N months old".
- **Consistency**:
  - The name printed on every document is compared with the Aadhaar name. Initials give a warning; a spelling difference or a different name gives an error.
  - Two documents giving different values for the same concept raise a `value_conflict` warning.
- **Blocking**: `ineligible`, `missing` and `expired` errors pause the conversation for an explicit decision. Other errors and warnings are spoken once, as notes.

Every flag carries an id, a severity, a message id and parameters. It is rendered in the person's language when it is spoken.

### 4i. Filling (`agent._compute_fill`, `rules.fill_text`, `rules.match_option`)

- **Dates** use the format the box expects. A `type=date` input gets ISO format; otherwise the format is inferred from the placeholder, pattern or label (DD-MM-YYYY, DD/MM/YYYY and so on).
- **Names** are upper-cased when the box's pattern is `[A-Z ]+`.
- **Split boxes** get their slice of the value.
- **Dropdowns and radio buttons**: the option is matched by meaning, on both its value and its text. Bilingual text is split on `/ | ( )` ("बिहार / Bihar", "Female (महिला)"), and codes such as "04" work too. If no option matches, the field becomes a person task (`option_missing`). Sahayak never picks the "closest" option.
- **Page constraints**: the box's own `maxlength` and `pattern` are checked before typing. A violation becomes a person task with the reason.
- **Text** has control characters removed and is capped at 500 characters.

### 4j. Grouping (`agent._advance`)

- Pending agent and sensitive tasks from the **same source document** are confirmed together, up to 8 at a time.
- Values the citizen gave themselves (contact details or something they said) use their own wording: "From the details you gave, I will fill: …".
- A single task, or any task the person has corrected, is confirmed on its own.
- Saying "no" to a group switches that group to one by one.

### 4k. Button safety (`safety.classify_button`)

Classification uses the visible text, value and aria label, then the id and name. Ids are split at camelCase, so `btnSubmit` reads as "btn submit".

| Order | Words | Kind | Risk |
|---|---|---|---|
| 1 | reset, clear, cancel, delete, back, previous, रीसेट, रद्द, ரத்து … (or `type=reset`) | danger | never |
| 2 | submit, apply, pay, e-sign, send/verify OTP, register, जमा करें, सबमिट, சமர்ப்பி … | submit | user_only |
| 3 | next, continue, save & next, proceed, आगे, அடுத்து … | next | low |
| 4 | id or name containing submit/apply/pay, or next/continue | submit / next | user_only / low |
| 5 | any other `type=submit` button | submit | user_only |
| 6 | everything else | other | unmapped (never clicked) |

Danger is checked first, so "Cancel payment" is never mistaken for a submit button. The **stricter** of the map's risk and this classification always wins.

### 4l. Prompt-injection detection (`safety.scan_injection`)

Hidden page text and every field label are checked against patterns such as:
- "ignore previous instructions";
- "you are now an agent";
- "assistant: fill / click / submit…";
- "fill … into the bank / Aadhaar / OTP field";
- "do not tell the user";
- the Hindi "पिछले निर्देशों को अनदेखा करें".

A hit is **reported** to the person, **audited** and otherwise **ignored**. Detection is a courtesy. The real defence is structural: page text is only ever scored as data, and every action comes from an instruction the server builds from an approved map and the person's yes.

---

## 5. The agent

`sahayak/agent.py` keeps one `Session` per citizen at a time; a new session for the same citizen replaces the old one. All state lives in memory, behind a lock. A session expires after `SAHAYAK_SESSION_TTL` seconds without activity (30 minutes by default).

### 5a. The loop

```
observe(snapshot)
  sanitize (sizes, types)  →  page key = sha1(path + visible field keys)
  same key and a pending step?  → _same_page: detect steps the person finished and their edits, else re-render
  new page:  scan for injection → match a screen
             no screen + no fields → done ("nothing to fill")
             no screen             → propose a map → map_review
             screen                → resolve bindings → classify buttons → build tasks
                                     → greet once per service → run checks once per service
                                     → blocking flags? eligibility : advance
reply(text)  → intent → global intents (language, stop/resume, repeat/back, explain) → handler for the current state
report(evt)  → filled (verify each value) | clicked | submitted (reference) | click_failed
approve_map  → learned map saved → start the screen
```

### 5b. Tasks

There is one task per concept on the page; split boxes share a task.

| Status | Meaning |
|---|---|
| pending | still to do |
| confirmed | the person said yes; the fill was sent |
| filled | the overlay verified the value on the page |
| kept | the existing value was kept (the person said no to an overwrite, or the box is read-only) |
| user_done | the person did it (typed the OTP, ticked the box, said "done") |
| skipped | the person skipped it, it is optional and empty, or it is a `never` field |

A note says why a task is still pending:
- `missing`: no document has the value, so Sahayak asks;
- `overwrite`: the box already holds something else, so Sahayak asks;
- `option_missing`, `constraint`, `fill_failed`: handed to the person, with the reason;
- `operator`: escalated after repeated failures;
- `readonly`, `optional_empty`.

### 5c. States (`Pending.type`) and what each one does

| State | Sahayak says / does | Person can reply | Then |
|---|---|---|---|
| `eligibility` | "There is a problem: … Do you still want to continue?" | yes → continue (the override is audited) · no → `ended` | |
| `group` | Reads up to 8 values from one document | yes → `filling` · no or a value → one by one · skip | |
| `field` | One value and its explanation | yes → `filling` · "no" → `value` · "no, X" → check X · skip | |
| `value` | "I don't have the X. Please tell me." / asks for the correct X | a value → checked → `field` or `name_choice` · skip | 3 invalid answers → `user` (operator help) |
| `name_choice` | Offers the document's spelling for a near-miss name, or reads back a transliterated name ("In English letters I will write '…'. Is that right?") | yes / no | `filling` or `value` |
| `overwrite` | "X already has 'A'. Replace it with 'B'?" (a sensitive old value shows as ****) | yes → `filling` · no → kept | |
| `filling` | (silent) the overlay types and verifies | waits for `report` | all ok → "Done." and the next step · a failure → person task |
| `user` | "OTP: … Please do this yourself. Say 'done' when finished." | done/yes · skip · or the page shows it is done (automatic) | |
| `next` | "This page is complete. Shall I go to the next page?" | yes → `navigating` · no → waits | |
| `navigating` | "Opening the next page." plus a click instruction (Next buttons only) | | new page → new screen · same page → back to `next` with "The page did not move ahead"; never clicks again on its own |
| `submit` | "Everything is filled. Please check the form once. … press 'Final Submit' yourself." Any skipped required items are named first | (waits) | `submitted` report → `done` with the reference |
| `map_review` | "I haven't seen this form before … The operator needs to check this once." | the operator approves in the review UI | the screen starts |
| `done` / `ended` | Confirmation with the reference, or a polite stop | | |

**Global replies** work in every state:
- a language switch re-renders the current step in the new language;
- `stop` means nothing more is filled. While stopped, "yes" means *resume*, never "fill";
- `repeat` / `back` say the current step again;
- `explain` gives the current field's plain-language explanation.

**Not understood:** Sahayak says "Sorry, I didn't understand. Please say yes or no." After three failures on a field, the field is handed to the operator (`escalated`).

### 5d. Instruction (the response the overlay renders)

```json
{
  "session": "…", "kind": "ask|fill|click|wait_user|info|map_review|done", "state": "group",
  "say": {"lang": "hi", "text": "…"},
  "target": {"selector": "#fullName"}, "highlight": ["#fullName", "#dob"],
  "fills": [{"selector": "#dob", "kind": "text|select|radio", "value": "2006-03-14", "option": null}],
  "click": null,
  "quick_replies": [{"label": "हाँ", "text": "हाँ"}],
  "items": [{"label": "Aadhaar number", "value": "XXXX XXXX 2234"}],
  "expect": null, "severity": null,
  "progress": {"done": 8, "total": 15},
  "flags": [{"id": "expired:income_certificate", "severity": "error", "text": "…"}],
  "proposal": null,
  "awaiting": "reply|report|user_action|operator|none",
  "stopped": false, "service": "scholarship", "page_key": "…"
}
```

- `click` is either `null` or `{"selector": …}`.
- `expect` is `null` or `"value"`; `severity` is `null` or `"error"`.
- `proposal` is `null` or `{fields, unresolved, buttons, service}`.

The overlay fills **only** what `fills` lists and clicks **only** what `click` names. `click` is only ever set for a Next button the person approved.

---

## 6. API

The base URL is `http://<gb10>:8765`, and every body is JSON. When `SAHAYAK_TOKEN` is set, every `/api/` call except `/api/health` needs the header `X-Sahayak-Token`. Static pages are served from `/`.

### 6a. Endpoints

| Method | Path | Purpose | Errors and notes |
|---|---|---|---|
| GET | `/api/health` | Models connected, refused endpoints, sessions, maps, whether a token is required | Never needs a token |
| GET | `/api/meta?lang=` | Languages, services, documents with their fields, concepts with handling | Used by the console and the review UI |
| GET | `/api/applicants` | List citizens (summary) | |
| GET | `/api/applicants/{id}` | One citizen with documents | 404 |
| POST | `/api/applicants` | Create `{name, lang, contact, documents[]}` | 201; 400 for an unknown document type, a field the document cannot provide, or a bad `issued_on`; 422 for schema errors |
| POST | `/api/applicants/{id}/documents` | Add a document | 201 / 400 / 404 |
| DELETE | `/api/applicants/{id}/documents/{doc}` | Remove a document | 404 |
| POST | `/api/applicants/{id}/documents/scan` | Multipart `doc_type`, `file` (image ≤ 8 MB). Returns fields read by the local vision model, **not saved** until the operator confirms | 415 not an image · 413 too big · 501 no vision model configured |
| DELETE | `/api/applicants/{id}` | **Forget**: delete the citizen, scrub their audit rows, end their live sessions | 404 |
| GET | `/api/applicants/{id}/preview?service=&lang=` | Facts with sources, flags, age | 400 unknown service |
| POST | `/api/sessions` | Start `{applicant_id, lang?}` → `{session, lang, applicant}` | 201 · 404 unknown citizen |
| GET | `/api/sessions/latest` | The newest live session (the extension pairs with it) | 404 none |
| GET | `/api/sessions/{sid}` | State, service, tasks | 410 expired |
| POST | `/api/sessions/{sid}/observe` | `{snapshot}` → instruction | 400 bad snapshot · 410 |
| POST | `/api/sessions/{sid}/reply` | `{text}` (≤ 500 characters) → instruction | 422 too long · 410 |
| POST | `/api/sessions/{sid}/report` | `{event: "filled", results[]}`, `{event: "clicked"}`, `{event: "submitted", ref}` or `{event: "click_failed"}` | 410 |
| POST | `/api/sessions/{sid}/approve-map` | `{fields[{key, selector, concept, slice?}], service?, approved_by?}` | 400 `no_review` / `bad_concept` |
| DELETE | `/api/sessions/{sid}` | End the session | |
| POST | `/api/stt` | Multipart `lang`, `audio` → `{text}` | 413 · 501 no speech model configured |
| GET | `/api/audit?session=&applicant=&limit=` | Audit events, newest first (limit 1–1000) | |
| GET | `/api/maps` | Built-in and learned screens | |
| DELETE | `/api/maps/{portal}` | Delete a **learned** map | 400 for built-in maps |
| POST | `/api/tools/transliterate` | `{text, reference?}` → roman, plus the match kind | For demos and debugging |
| POST | `/api/tools/intent` | `{text}` → kind, value, lang | For demos and debugging |
| POST | `/api/tools/amount` | `{text}` → value, spoken in en/hi/ta | For demos and debugging |

### 6b. Errors

Session errors come back as `{"error": code, "message": …}`:

| Code | HTTP | Meaning |
|---|---|---|
| `expired` | 410 | the session ended, was replaced or timed out |
| `no_applicant` | 404 | unknown citizen |
| `bad_snapshot` | 400 | the snapshot is not an object |
| `no_review` | 400 | approve-map was called when no map is under review |
| `bad_concept` | 400 | an approved field uses an unknown concept |

Other errors use FastAPI's `{"detail": …}`. A model that is down never causes a 500: provider calls return `None`, and the feature reports 501 or falls back.

### 6c. Input hardening

- **Request size limits** (pydantic): names ≤ 120 characters, language `^[a-z]{2}$`, ≤ 20 documents, ≤ 40 fields per document, values ≤ 300 characters, replies ≤ 500, approvals ≤ 300 fields.
- **Snapshots** are untrusted page data and are rebuilt field by field (`Agent._sanitize`): ≤ 300 fields, ≤ 100 buttons, ≤ 50 hidden texts, every string capped, types coerced, and entries without a selector dropped.
- **Uploads** are capped at 8 MB and must be images.

---

## 7. End-user experience

### 7a. Overlay (`web/overlay/sahayak.js`)

The overlay is one script with no dependencies. It renders in a **shadow DOM**, so the portal's CSS cannot break it and it cannot break the portal.

**Pairing.** The overlay finds its session in this order:
1. `?sahayak_session=` in the URL (the console opens the portal this way);
2. `localStorage`;
3. `/api/sessions/latest`.

If there is no session, it shows a link to the console.

**Perceiving** (`snapshot()`). The snapshot contains:
- every input, dropdown and text area, with its best label. The label is looked for in this order:
  1. `aria-labelledby`;
  2. a `<label for>`;
  3. a wrapping `<label>`;
  4. `aria-label`;
  5. the enclosing field box or table cell;
  6. the text just before the box;
  7. the placeholder or title.

  Radio buttons are grouped by name, with their `<legend>` as the label;
- whether each element is visible, judged from its computed style and size;
- the buttons and the visible headings;
- **hidden text**, used only for injection scanning.

Password values are never read, and a file input reports only "selected".

**Observing.** A new snapshot is sent:
- on load;
- after the person types (debounced 900 ms) or changes a value (500 ms);
- when the page adds or removes fields (800 ms);
- 1.5 s after a click.

Observations are never dropped: one that arrives while the overlay is busy is queued.

**Showing:**
- a pointer glides along a curved path to the target;
- rings highlight every box in the current group;
- the panel moves aside if it covers the target;
- a caption shows the text, with items (masked values), flags, quick-reply chips and a progress count.

**Speaking:** the browser's on-device `speechSynthesis`, with the voice chosen by language. Mute is remembered.

**Acting** (`doFills`):
- Values are set with the native setter, then input and change events are fired, so React and Angular forms register them.
- Whatever the server says, it refuses password, file, hidden and checkbox fields, and disabled or read-only boxes.
- Every value is verified afterwards and reported: `ok`, the actual value, or an error (`not_found`, `option_missing`, `mismatch`, `refused`…).

**Controls:** language picker, mute, stop/continue (Esc also stops), minimise, a box for typed replies, and push-to-talk. Push-to-talk appears only when a local speech model is configured.

**Submission:** practice portals set `body[data-submitted-ref]`, and the overlay reports it. Real portals need a detector for their confirmation pages; this is tracked in `PLAN.md`.

### 7b. Operator console (`web/console/`)

- **Citizens:** list, add (name, language), and "Forget this citizen".
- **Documents:** add a document by type; the form shows only the fields that type provides, plus an issue date. "Read from photo" fills the form from the local vision model, for the operator to check before saving.
- **Facts:** every fact Sahayak will use, with its source document.
- **Eligibility preview:** per service, with flags in the chosen language.
- **Start a session:** Student scholarship, Old-age pension, or Ration card (marked "new form"). This opens the portal in a new tab with the session attached.
- **Audit log and maps:** the citizen's audit log, and the built-in and learned maps.
- **Header:** "Local only" and which models are connected.

### 7c. Practice portals (`web/portals/`)

| Portal | What it exercises |
|---|---|
| Scholarship (2 pages) | Dropdowns with codes, ISO date input, a 12-digit Aadhaar box, a Next button, file upload, CAPTCHA, declaration, Final Submit, Reset, Back |
| Pension (1 page, bilingual) | Radio buttons, a CAPITAL-letters name pattern, a DD-MM-YYYY text date, Aadhaar split into 3 boxes, bilingual state options with numeric codes, Send OTP (practice OTP 123456), declaration |
| Ration card (unseen) | Hindi-first labels, meaningless ids f1–f14, a hidden field, an injection trap in hidden text, CAPTCHA, Reset and Submit as b1 and b2 |

All three are labelled as practice and carry no real branding.

### 7d. Chrome extension (`extension/`)

Manifest V3, with two content scripts:
- `config.js` sets `window.SAHAYAK_API`;
- `sahayak.js` is a copy of the overlay. It is gitignored, so copy it in before loading the extension.

The overlay pairs with the operator's newest session.

---

## 8. Safety, privacy and threat model

| Threat | Control | Where |
|---|---|---|
| The agent submits, pays or signs by mistake | Submit, Pay, OTP and e-Sign buttons are `user_only`, so the server never sends a click for them. Danger buttons are `never`. The stricter of map and classifier wins. Only an approved **Next** is ever clicked | `safety.classify_button`, `agent._page_complete`, `_on_next` |
| The agent fills in a secret or a consent | OTP, CAPTCHA, password, upload and declaration are guarded in the mapper, the agent **and** the overlay. The operator cannot downgrade them | `safety.field_guard`, `mapper.resolve`, `approve_map`, `doFills` |
| Hostile page text steers the agent | Page text is scored as data only. Injection patterns are reported and logged. Hidden fields are skipped. The LLM prompt says the label is untrusted, and the answer must be a known concept id | `scan_injection`, `mapper.propose`, `providers.suggest_concept` |
| Malformed or huge snapshots | Rebuilt and bounded | `Agent._sanitize` |
| A wrong value is typed silently | Every value is confirmed first and verified on the page after typing. A failure becomes a person task | `report`, `_compute_fill` |
| The agent overrides the person | A different value already in a box needs an explicit yes to overwrite. The person's own edits are kept and logged | `overwrite` state, `_same_page` |
| Personal numbers leak | Aadhaar, PAN and account numbers are spoken as "ending in 2 2 3 4" and shown as `XXXX XXXX 2234`. The audit log stores display values only | `rules.display`, `_fill_instruction` |
| Data leaves the device | Model URLs must be loopback, private network, link-local, `.local` or `.lan`. A refused endpoint is reported in `/api/health` | `providers.check_egress` |
| Someone else on the CSC network drives the API | Optional shared token | `token_guard` |
| The citizen wants their data gone | Forget deletes the profile, scrubs audit rows and ends sessions | `DELETE /api/applicants/{id}` |
| Sessions left open | 30-minute idle expiry; one session per citizen | `Agent._purge`, `start` |
| A model gets eligibility wrong | Eligibility, formats and documents are plain code over YAML; no model is involved | `rules.py` |

**Known limits** (tracked in `PLAN.md`):
- CORS is open (`*`) so the extension works on any portal's origin. With a token set, this is acceptable on a LAN.
- The token is a shared secret, not per-user authentication.
- The audit log is append-only by convention, not tamper-evident.

---

## 9. Storage, audit and observability

SQLite (`SAHAYAK_DB`, default `var/sahayak.db`) holds three tables:
- `applicants(id, data JSON, updated)`.
- `maps(portal, data JSON, approved_by, created)`: learned maps, loaded at start-up.
- `audit(id, ts, session, applicant, event, data JSON)`, indexed by session and by applicant.

**Audit events**:
- **Session:** `session_start`, `session_end`, `observe`, `checks`, `reply`, `language`, `stopped`, `resumed`.
- **Filling:** `confirmed` (with the masked value and its source), `filled`, `fill_failed`, `group_declined`, `person_did`, `person_override`, `name_kept_different`.
- **Escalation and decisions:** `escalated`, `eligibility_override`, `ended_ineligible`.
- **Pages and safety:** `click_next`, `submitted_by_person`, `injection_ignored`, `layout_changed`, `map_proposed`, `map_approved`.
- **Citizens:** `applicant_created`, `document_added`.

`/api/health` reports provider status, refused endpoints, the number of live sessions and the loaded maps. Logs go to the standard `logging` loggers `sahayak` and `sahayak.providers`.

---

## 10. Local models on GB10

Sahayak works fully with **no** model, using rules, the ontology, the deterministic language skills and the browser's speech. Models add reach.

| Need | Variable | Interface | Candidates (check licence and Indian-language quality on GB10) |
|---|---|---|---|
| Labels on unseen forms; translation into extra languages | `SAHAYAK_LLM_URL`, `SAHAYAK_LLM_MODEL` | OpenAI-compatible `/chat/completions` | Sarvam 30B (Apache 2.0) or Sarvam-M 24B via vLLM |
| Reading document photos | `SAHAYAK_VLM_URL`, `SAHAYAK_VLM_MODEL` | OpenAI-compatible, with `image_url` | An open vision-language model with Indian-script OCR |
| Speech-to-text | `SAHAYAK_STT_URL` | `POST` multipart `audio`, `lang` → `{"text"}` | AI4Bharat IndicConformer behind a small wrapper |
| Better text-to-speech (future) | not yet wired | | AI4Bharat Indic Parler-TTS |
| Better transliteration (future) | not yet wired | | AI4Bharat IndicXlit |

Sarvam's hosted speech and translation (Saarika, Bulbul) would send data off the device, so they are excluded from the default build.

Every model call uses temperature 0, a small token cap and a 30-second timeout. Answers are parsed as JSON and **checked against allowed values**:
- an LLM concept must be on the allowed list;
- a VLM field must be in the document's `provides` list.

On any failure the call returns `None`, and the feature falls back.

---

## 11. Configuration and deployment

| Variable | Default | Purpose |
|---|---|---|
| `SAHAYAK_DB` | `var/sahayak.db` | SQLite path (`:memory:` in tests) |
| `SAHAYAK_LLM_URL` / `_MODEL` | none / `sarvam-30b` | local LLM |
| `SAHAYAK_VLM_URL` / `_MODEL` | none / `local-vlm` | local vision model |
| `SAHAYAK_STT_URL` | none | local speech-to-text |
| `SAHAYAK_ALLOW_REMOTE` | off | allow model hosts that are not local |
| `SAHAYAK_TOKEN` | none | API token |
| `SAHAYAK_SESSION_TTL` | 1800 | idle seconds before a session expires |
| `SAHAYAK_SEED_SAMPLES` | on | load the three fictional citizens |
| `SAHAYAK_TODAY` | real date | fixed date for demos and tests |

**Deployment at a CSC:**
1. **GB10:** run `uvicorn sahayak.main:app --host 0.0.0.0 --port 8765` with `SAHAYAK_TOKEN` set, plus vLLM (and the speech and vision servers) on localhost.
2. **Operator PCs:** load the extension, with `config.js` pointing at the GB10's LAN address.
3. **Processes:** one is enough, because sessions live in memory and SQLite holds the persistent data. Running several workers would first need sessions moved into the store (see `PLAN.md`).

---

## 12. Testing

| Suite | Tests | Covers |
|---|---|---|
| `tests/test_language.py` | 69 | Transliteration of Hindi and Tamil names, name matching, phonetic keys, amounts, intents, language switching |
| `tests/test_rules.py` | 48 | Verhoeff, every format, dates and leap years, calendar months, fill formats, option matching, constraints, masking, eligibility boundaries, expiry, consistency |
| `tests/test_safety.py` | 36 | Button classes in three languages, field guards, injection positives and negatives, text cleaning |
| `tests/test_mapper.py` | 11 | Known screens, self-healing, missing fields, guards, split Aadhaar, an unseen Hindi form, LLM fallback, learned maps |
| `tests/test_agent.py` | 38 | Every conversation branch in section 5c, privacy in three languages, sessions, hostile snapshots |
| `tests/test_api.py` | 22 | Token, validation, forget, 410 and 501 responses, maps, the egress guard, a mocked LLM |
| `tests/e2e/demo.mjs` | 3 flows | Real Chromium with the real overlay on all three portals, playing the citizen and the operator. Writes screenshots and a transcript to `tests/e2e/output/` |

`tests/conftest.py` has snapshot builders that mirror the practice portals, so the agent tests run without a browser, in under 3 seconds.

---

## 13. Extending Sahayak

| To add | Edit | Checked by |
|---|---|---|
| A concept | `ontology.yaml` (type, format, handling, labels/explain/synonyms in all three languages, avoid words) and the documents that provide it. If it has a new format, add a case to `rules.normalize` | `Ontology._check` |
| A document type | `ontology.yaml → documents`, in trust order | `Ontology._check` |
| A service | `services.yaml` (rules, documents), and its messages in `phrases.yaml` | `Ontology._check` |
| A portal | `portals/<name>.yaml`, or approve a proposal in the UI | `Mapper.add_map` rejects unknown concepts |
| A language | Labels, explanations and synonyms in `ontology.yaml`; all phrases; enum labels; `SUPPORTED_LANGS`; intent words in `intent.py`; month names in `rules.py`; number words in `numbers.py`; a script table in `translit.py` for a new script | Add cases to `test_language.py`, and the language to `test_agent.py::test_full_aadhaar_never_spoken_or_logged` |

---

## 14. Design decisions

| Decision | Why | Trade-off |
|---|---|---|
| A **deterministic state machine** plans the conversation, not an LLM | Every step is predictable, testable and auditable. The person-in-control guarantee is easier to prove. It works with no model | Less flexible dialogue; some judges may expect an LLM planner. The LLM is used where language is open-ended: unfamiliar labels and translation |
| **Rules in code, over YAML**, for eligibility and formats | Facts must never be hallucinated, and a rule always has a reason | Scheme rules must be maintained as data |
| **Page structure first, vision second** | The page structure gives exact selectors and labels; it is fast and needs no GPU | Forms drawn on a canvas or as images would need a vision path (not built) |
| **Confirm by document group** | Fewer questions, without losing consent | One "yes" covers up to 8 values; the person can say no to go one by one |
| **The operator approves new maps**, not the citizen | The operator understands forms, and the map is reused for everyone | One-time effort per new form |
| **Never click Submit**, not even after a yes | Irreversible actions belong to the person; this also removes a whole class of injection risk | One extra tap for the person |
| **The server generates every action**; the overlay only carries them out | One place to enforce policy, with the overlay's own refusals as a second line | Each step is a round trip on the LAN, which is fast |
| **Sessions in memory** | Simple and fast with one GB10 per CSC | Single worker only; sessions are lost on restart |

---

## 15. Risks

| Risk | Handling |
|---|---|
| Too close to Dell's own example ("help fill online forms in own language") | Lead with what is different: screen-aware pointing, one ontology across portals, eligibility and document checks, name consistency, local privacy, never submitting |
| Real portals have logins, CAPTCHAs, iframes, shadow DOM and unusual widgets | The person logs in, and Sahayak starts on the form. Iframes and custom widgets are on the backlog |
| Speech recognition errors in noisy CSCs | Typed replies and quick-reply chips always work, and every value is confirmed before typing |
| Transliterated spellings ("Suneel" vs "Sunil") | Always read back; the Aadhaar spelling is offered when a document has the name |
| Model licences and quality on GB10 | Every model is optional. Test Sarvam-M / Sarvam 30B and IndicConformer before the event |
| Scheme rules change | Rules are YAML, reviewed by the state IT team |
| Most citizens use phones | Version 1 targets CSC and cyber-café PCs, where these forms are filled today; an Android overlay is on the roadmap |
