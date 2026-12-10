# Sahayak: Architecture

A screen-aware, voice-first agent that guides people through **any** Indian government portal in their own language. It is grounded in a semantic citizen-services ontology and runs fully on a local Dell Pro Precision with GB10.

**Inspiration:** screen-aware desktop assistants (such as Clicky) that see the screen, talk to the user and point at what to click.
**What Sahayak adds:**
- a semantic ontology that makes one agent work across many portals
- fixed eligibility and document rules
- an Indian-language skills layer, in the style of Sarvam's tools, running on local open models

**Status:** built and tested. The README lists every module, and `docs/edge-cases.md` lists every edge case with its test. Speech, document reading and the LLM use local models when they are configured; without them Sahayak still runs on rules, the ontology and the browser's own speech.

## Design principles

1. **One ontology, many portals.** The agent understands *concepts* (applicant name, annual income, Aadhaar number), not page layouts. A new portal is a new mapping, not new code.
2. **Use rules for facts and the LLM for language.** Eligibility, document checks and formats are code. The LLM explains, translates, plans and proposes mappings.
3. **Keep a person in control.** The agent fills and points. Submit, Pay, e-Sign and anything that triggers an OTP are always done by the person, after a spoken or tapped "yes".
4. **Keep everything local.** Screens, documents, Aadhaar and bank details never leave the GB10. No hosted APIs in the data path.
5. **Meet users in their language.** Voice first, code-mixed speech welcome (Hinglish, Tanglish), plain-language explanations rather than literal translations.

## System overview

```
┌──────── Citizen / CSC computer (browser) ────────┐        ┌───────────────── Dell Pro Precision GB10 ─────────────────┐
│                                                   │        │                                                            │
│  Browser extension                                │  LAN   │  Perception                                                │
│   • reads page structure + accessibility tree     │◄──────►│   • page-structure parser (primary)                        │
│   • screenshots (fallback)                        │  WS    │   • vision-language model (fallback, document reading)     │
│   • overlay: pointer, highlight, captions         │        │                                                            │
│   • fills fields only after the agent says "safe" │        │  Ontology layer                                            │
│                                                   │        │   • citizen-services knowledge graph                       │
│  Mic / speaker                                    │        │   • screen-to-concept mapper (portal maps)                 │
│  Scanner / phone camera → documents               │        │   • rule engine (eligibility, documents, formats)          │
└───────────────────────────────────────────────────┘        │   • action allowlist                                       │
                                                              │                                                            │
                                                              │  Language skills (Sarvam-style, local)                     │
                                                              │   • speech-to-text · language ID · translation             │
                                                              │   • transliteration · simplification · text-to-speech      │
                                                              │                                                            │
                                                              │  Agent loop (planner + skills as tools)                    │
                                                              │  Local store: applicant profile, documents, audit log      │
                                                              └────────────────────────────────────────────────────────────┘
```

## 1. The semantic ontology

The core of the system: what the agent knows, what it may do, and why. Written once in a language-neutral form; aligned with schema.org (`GovernmentService`, `Person`) where that fits.

### 1a. Citizen-services knowledge graph

| Concept | Key properties | Linked to |
|---|---|---|
| `Person` | name (native script + Roman), date of birth, gender, address, category, annual income | holds `Document`, makes `Application` |
| `Document` | type, number, issuer, issue date, expiry | **provides** `Person` properties (e.g. Aadhaar → name, DOB, address) |
| `DocumentType` | Aadhaar, PAN, ration card, income certificate, caste certificate, bank passbook, marksheet | validated by `FormatRule` |
| `BankAccount` | account number, IFSC, holder name | linked to `Person` |
| `Service` | e.g. scholarship, old-age pension, birth certificate | **requires** `DocumentType`, **has** `EligibilityRule` |
| `EligibilityRule` | condition on `Person` properties (income ≤ limit, age ≥ 60, state of residence) | belongs to `Service` |
| `Application` | service, status, reference number | for `Service`, by `Person` |
| `Portal` / `Screen` / `Field` / `Action` | URL patterns, selectors, risk level | `Field` **binds to** a `Person` / `Document` property |

Every concept carries labels and plain-language explanations in many languages, for example `Person.annualIncome` → "वार्षिक आय — पूरे परिवार की एक साल की कमाई". Adding a language means adding labels.

The key idea is the chain **Field → Concept → Document**. When a portal asks for "Applicant Name (as per Aadhaar)", the agent knows which concept that is, which document holds it, and which rules apply, on any portal.

### 1b. Portal maps (screen-to-concept)

Each portal screen is described as data:

```yaml
portal: practice-scholarship
service: scholarship
screens:
  - id: applicant
    match: {path: "/portals/scholarship/step1.html"}
    fields:
      - {selector: "#fullName", concept: person.name}
      - {selector: "#dob", concept: person.dob}
      - {selector: "#aadhaar", concept: aadhaar.number}
    actions:
      - {selector: "#nextBtn", kind: next, risk: low}
      - {selector: "#resetBtn", kind: danger, risk: never}
```

This is the real format (`sahayak/data/portals/`). The document a value comes from is not in the map: the ontology knows which documents provide each concept and picks the most trusted one the citizen has. If a portal renames a field, the mapper finds it again by meaning ("self-healing").

**Scaling to new portals.** On a screen with no map, the mapper scores each field's label, name, id, type and options against the ontology's synonyms in every language, and the local LLM (if configured) suggests concepts for the rest. It proposes the bindings. An operator approves them once, and the map is saved and reused for everyone. The ontology stays fixed; only maps grow.

### 1c. Rule engine

| Kind | Examples |
|---|---|
| Eligibility | income below the scheme limit; age ≥ 60 for pension; resident of the state |
| Required documents | the service needs an income certificate issued in the last 12 months |
| Formats | Aadhaar 12 digits with a valid checksum; IFSC format; PIN code; date formats |
| Consistency | the name on the form matches the Aadhaar spelling; bank holder name matches the applicant |

Every failed rule becomes a **flag** with a spoken reason: "आपकी आय प्रमाण पत्र 14 महीने पुराना है। इस योजना के लिए 12 महीने से नया चाहिए।" ("Your income certificate is 14 months old. This scheme needs one newer than 12 months.")

### 1d. Action allowlist

| Risk | Examples | Who acts |
|---|---|---|
| `read` | explain a field, point at it | agent |
| `low` | type into a mapped field, save a draft | agent, after the value is confirmed |
| `user_only` | Submit, Pay, e-Sign, Send OTP | person only; the agent points and waits |
| `never` | Reset, Cancel, Back, Delete | nobody; the agent never clicks them |
| unmapped | anything not in a portal map | nobody; the agent only explains |

Text on a page cannot add actions, because actions come only from approved maps. This is the main defence against prompt injection.

## 2. Language skills (Sarvam-style, on-device)

Each skill is a tool the agent can call. All run locally on the GB10.

| Skill | What it does | Why it matters |
|---|---|---|
| `listen` | Speech-to-text, including code-mixed speech | People say "income certificate wala page" |
| `detect_language` | Identifies the user's language and script | Picks the voice and labels automatically |
| `translate` | Field labels and help text into the user's language | Cached per concept, so it's fast and consistent |
| `simplify` | Turns official wording into plain speech | "Domicile" → "आप किस राज्य के स्थायी निवासी हैं" |
| `transliterate` | Native script ↔ Roman for names and addresses | Keeps the spelling the same as on the Aadhaar, the top cause of rejections |
| `speak_numbers` | Reads amounts and dates the local way | "ढाई लाख", not "two hundred fifty thousand" |
| `speak` | Text-to-speech in the user's language | A natural voice builds trust |

**Candidate models** (confirm the licence and Indian-language quality on GB10 before the event):

| Need | Candidates |
|---|---|
| Planner / explainer LLM | Sarvam 30B (Apache 2.0, open weights) or Sarvam-M 24B; fall back to another open model if tool calling is weak |
| Speech-to-text | AI4Bharat IndicConformer |
| Translation | AI4Bharat IndicTrans2 |
| Transliteration | AI4Bharat IndicXlit |
| Text-to-speech | AI4Bharat Indic Parler-TTS |
| Document reading | An open vision-language model with Indian-script OCR |

Sarvam's own speech and translation models (Saarika, Bulbul) are offered as a hosted API. Using them would send data off the device, so they are out of the default build. At most they could be an opt-in cloud mode.

## 3. Agent loop

```
perceive   → page structure (+ screenshot) → current Portal/Screen + Field values
ground     → bind elements to concepts via the portal map (or propose a new map)
recall     → the applicant's profile and documents from the local store
plan       → next step toward the goal ("fill Applicant Details")
validate   → rule engine → flags
explain    → simplify + translate + speak; pointer on the target field
confirm    → the person says yes / no / a correction (in any language)
act        → fill (low risk) or point and wait (user_only)
log        → audit entry: what, from which document, which rule, who confirmed
```

## 4. Document ingestion

1. Scan or photo → vision model / OCR → text in the original script.
2. Classify the `DocumentType`; extract properties into the schema.
3. Transliterate names and addresses to Roman script, matching the Aadhaar spelling.
4. Build the applicant profile. Conflicts between documents become flags to resolve before any form is touched.

## Demo plan

Real portals need logins and OTPs and should not see test submissions. The demo uses **three local, unbranded sandbox forms** with different layouts, clearly labelled as practice:

1. **Scholarship form:** the agent fills it from Aadhaar, an income certificate and a bank passbook; it flags an income certificate that is too old.
2. **Pension form:** a different layout, the **same ontology**. The agent fills it straight away and checks age eligibility.
3. **A form the agent has never seen:** Hindi labels and meaningless ids (f1–f14). The mapper proposes bindings, the operator approves them, and the agent continues. A hidden prompt-injection trap on the page is reported and ignored. This proves it is generic.

Throughout, the agent speaks Hindi to the citizen, handles a Hinglish correction, and stops at Submit for the person. End with the audit log and a network monitor showing nothing left the machine.

## Risks and how we handle them

| Risk | Handling |
|---|---|
| Too close to Dell's IT example ("help fill online forms in own language") | Lead with what's different: screen-aware pointing, ontology across portals, eligibility and document checks, name consistency, local privacy, no payments |
| "Any portal" is too big for 24 hours | The ontology is generic; the demo proves it on 3 forms, including one unseen |
| LLM gets a rule wrong | Eligibility and formats come from the rule engine, never the LLM |
| Prompt injection from page text | Actions come only from approved portal maps |
| Speech-to-text errors in noisy CSCs | Yes/no confirmation, on-screen captions, tap to confirm |
| Most citizens use phones | Version 1 targets CSC and cyber-café PCs (where the forms are filled today); Android overlay is on the roadmap |
| Model licences | Use only open-weight models with licences that suit the project; check before the event |

## 24-hour build split (team of 4)

| Person | Hours 0–8 | Hours 8–16 | Hours 16–24 |
|---|---|---|---|
| A: Ontology + rules | Knowledge graph, labels, rules with tests | Portal maps for 2 sandboxes | Proposing maps for unseen forms, flag explanations |
| B: Agent + models | Load LLM + vision model on GB10, agent loop | Document reading into the schema | Latency tuning, failure paths |
| C: Client | Extension, page reading, overlay pointer | Autofill, confirm UI | Demo flow, captions |
| D: Language skills | Speech-to-text, text-to-speech, language ID | Translate, simplify, transliterate | 3 sandbox forms, sample documents, pitch, rehearsal |

Before the event: prove the models run on GB10 in Hindi, and write the ontology, rules and sandboxes (none of these need the hardware).
