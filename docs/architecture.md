# Sahayak: Architecture

A screen-aware, voice-first agent that guides small shop owners through the GST portal in their own language. It is grounded in a GST ontology and runs fully on a local Dell Pro Precision with GB10.

Inspired by screen-aware desktop assistants that see the screen, talk to the user and point at what to click. Sahayak adds three things: a domain ontology, fixed validation rules, and Indic voice.

## Design principles

1. **Ground every action in the ontology.** The agent acts only on screen elements it has mapped to a known GST concept. Anything unmapped is explained, never touched.
2. **Use rules for facts and the LLM for language.** GSTIN checksums, HSN-to-rate checks and due dates are code. The LLM explains, translates and plans.
3. **Keep a person in control.** The agent fills and points. It never clicks Submit, File, Pay or anything that sends an OTP. Those need a spoken or tapped "yes" and are always done by the user.
4. **Keep everything local.** Screenshots, bill photos, GSTINs and bank details never leave the GB10. This is the reason the product needs local hardware.

## System overview

```
┌──────────── Shop computer (browser) ─────────────┐        ┌────────────── Dell Pro Precision GB10 ──────────────┐
│                                                   │        │                                                      │
│  Browser extension                                │  LAN   │  Perception                                          │
│   • reads page structure + accessibility tree     │◄──────►│   • page-structure parser (primary)                  │
│   • screenshots (fallback for PDFs and images)    │  WS    │   • vision-language model (fallback + bill OCR)      │
│   • overlay: pointer, highlight, captions         │        │                                                      │
│   • fills fields only after the agent says "safe" │        │  Ontology layer                                      │
│                                                   │        │   • GST domain graph                                 │
│  Mic / speaker                                    │        │   • screen-to-concept mapper                         │
│  Phone camera → bill photos                       │        │   • rule engine (validation + action allowlist)      │
└───────────────────────────────────────────────────┘        │                                                      │
                                                              │  Agent loop (planner + tools)                        │
                                                              │  Speech: Indic speech-to-text / text-to-speech       │
                                                              │  Local store: bills, entries, audit log              │
                                                              └──────────────────────────────────────────────────────┘
```

## The ontology layer

This is the core of the system: what the agent knows, what it may do, and why.

### 1. GST domain graph

Concepts and how they relate, written once and independent of language.

| Concept | Key properties | Linked to |
|---|---|---|
| `Business` | legal name, GSTIN, state code | files `Return` |
| `Invoice` | number, date, taxable value, place of supply | issued by / to `Business`, has `LineItem` |
| `LineItem` | description, HSN code, quantity, value | taxed at `TaxRate` |
| `GSTIN` | 15 characters, state code, PAN, checksum | identifies `Business` |
| `TaxRate` | CGST/SGST or IGST split | applies to `HSNCode` |
| `Return` | type (GSTR-1, GSTR-3B), period, due date | made of `Invoice` |
| `InputTaxCredit` | eligible amount | comes from `Invoice` |

Each concept carries labels in several languages, for example `GSTIN` → "GST எண்" (Tamil), "जीएसटी नंबर" (Hindi). Adding a language means adding labels, not retraining.

### 2. Screen-to-concept map

Each portal screen is described as a `Screen` with `Field` and `Action` elements, and each one is bound to a concept:

```yaml
screen: gstr1.b2b_invoice_add
match: { url_contains: "/returns/gstr1", heading: "Add Invoice" }
fields:
  - { selector: "#ctin", concept: Invoice.recipient.GSTIN }
  - { selector: "#inum", concept: Invoice.number }
  - { selector: "#idt", concept: Invoice.date }
  - { selector: "#val", concept: Invoice.value }
actions:
  - { selector: "button.save", kind: save, risk: low }
  - { selector: "button.submit", kind: submit, risk: user_only }
```

*Selectors are illustrative; real ones are captured during the build.*

When a screen does not match a known map, the vision model proposes bindings. These are shown to the user as suggestions and are never acted on automatically.

### 3. Rule engine

Fixed checks that run before any field is filled:

- GSTIN format and checksum; state code matches place of supply.
- Tax rate matches the HSN code; CGST+SGST for sales within the state, IGST for sales to other states.
- Invoice date falls in the return period; no duplicate invoice numbers.
- Totals add up: line items → taxable value → tax.

Each failed rule produces a **flag** with a reason the agent can say aloud: "This bill's GST number belongs to Karnataka, but it charges CGST and SGST. Should it be IGST?"

### 4. Action allowlist

| Risk level | Examples | Who acts |
|---|---|---|
| `read` | explain a field, point at it | agent |
| `low` | type into a mapped field, Save draft | agent, after the user confirms the value |
| `user_only` | Submit, File, Pay, anything that sends an OTP | user only; the agent just points |
| unmapped | anything not in the ontology | nobody; the agent only explains |

This also protects against prompt injection: text on the page cannot add actions, because actions come only from the ontology.

## Agent loop

```
perceive   → page structure (+ screenshot) → current Screen + Field values
ground     → bind elements to concepts; load the user's pending bills
plan       → next step toward the goal (e.g. "add invoice 37 of 400")
validate   → rule engine on the proposed values → flags
explain    → Indic text-to-speech + captions; pointer on the target field
confirm    → user says yes / no / corrects by voice
act        → fill (low risk) or point and wait (user_only)
log        → append to the audit log (what, why, who confirmed)
```

## Bill ingestion

1. Photo from the phone → vision model / OCR → raw text.
2. Extract into an `Invoice` with `LineItem`s, schema-constrained to the ontology.
3. Run the rule engine → clean entries plus flagged entries.
4. Flagged entries are asked about by voice in batches ("12 bills need your check").

## Tech stack (candidates to confirm on GB10)

| Layer | Candidate | Notes |
|---|---|---|
| LLM (planning, explanation) | Open-weight instruction model that fits in GB10 memory | Must handle Tamil and Hindi well; test early |
| Vision-language model | Open-weight VLM | Bill OCR plus screen fallback |
| Speech-to-text | AI4Bharat Indic models | Tamil first, Hindi second |
| Text-to-speech | Indic text-to-speech model | Natural voice matters for trust |
| Ontology store | YAML/JSON-LD source → in-memory graph (rdflib or NetworkX) | No heavy reasoner needed |
| Rules | Plain Python with tests | Fixed, testable, explainable |
| Client | Chrome extension (Manifest V3) + WebSocket | Page structure, overlay, autofill |
| Agent runtime | Python service; evaluate NemoClaw from the workshops | Tool calling over ontology-typed tools |
| Storage | SQLite | Bills, entries, audit log |

## Demo plan

The live GST portal needs a login and OTP, and a real filing should not happen on stage. The demo uses a **local sandbox form that follows the GSTR-1 invoice flow**: unbranded, clearly labelled as a practice environment, and running on the GB10. The same screen maps and rules point at the real portal in production.

Demo script (about 4 minutes):
1. Lakshmi photographs 20 sample bills; the agent says "17 are ready, 3 need your check."
2. She opens the GSTR-1 sandbox; the agent greets her in Tamil and points at "Add invoice".
3. The agent fills one invoice field by field, saying what each field means.
4. A flagged bill: wrong tax type for an out-of-state buyer. The agent explains; she says "change it".
5. She reaches Submit; the agent points and waits. She submits herself.
6. Show the audit log and the network monitor: nothing left the machine.

## Risks and how we handle them

| Risk | Handling |
|---|---|
| Portal layout changes | Screen maps are data, not code; the vision fallback proposes new bindings |
| LLM gets a tax fact wrong | Facts come from the rule engine, never from the LLM |
| Prompt injection from page text | Actions come only from the ontology allowlist |
| Poor Tamil speech-to-text in a noisy shop | Confirm by yes/no, show captions, allow a tap to confirm |
| Users mostly on phones | Version 1 targets shop computers and Common Service Centre or cyber-café PCs; Android overlay is on the roadmap |

## 24-hour build split (team of 4)

| Person | Hours 0–8 | Hours 8–16 | Hours 16–24 |
|---|---|---|---|
| A: Ontology + rules | GST graph, labels, rules with tests | Screen maps for the sandbox | Flag explanations, polish |
| B: Agent + models | Load models on GB10, agent loop | Bill extraction into the schema | Latency tuning, failure paths |
| C: Client | Extension, page reading, overlay pointer | Autofill, confirm UI | Demo flow, captions |
| D: Voice + demo | Tamil speech-to-text and text-to-speech | Voice confirm loop | Sandbox, sample bills, pitch, rehearsal |

Before the event: prove the models run on GB10 and handle Tamil, and write the ontology and rules (they don't need the hardware).
