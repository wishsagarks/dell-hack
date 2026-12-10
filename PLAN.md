# PLAN.md: Sahayak project plan and tracker

**Read this first in every new session.** It holds:
- the context and the rules;
- how to get running in 2 minutes;
- what is done, with evidence;
- every case handled, from user journey to API to algorithm to end-user experience;
- what is next, in priority order.

Update the tracker tables and the **Session log** at the end of every session.

Other documents:

| File | What it is |
|---|---|
| `docs/architecture.md` | Detailed design: journeys, data, algorithms, states, API, UX, safety |
| `docs/edge-cases.md` | Every edge case and the test that proves it |
| `docs/rubric.md` | Our judging rubric and honest self-score (85/100) |
| `docs/brief-mapping.md` | How the idea maps to Dell's brief |
| `buildathon-brief.md` | Dell's brief, in Markdown |
| `concept-note.md` | The concept-note source text; `submission/` has the docx and PDF |
| `README.md` | Run instructions and the demo script |

---

## 1. Context

| Item | Value |
|---|---|
| Event | Dell Technologies Buildathon, powered by Dell Pro Precision with GB10 |
| Track | **Track 2 · AI for Bharat**, **IT** category |
| Idea | **Sahayak**: a screen-aware, voice-first agent that guides citizens through any Indian government form in their language, built on a semantic ontology, with the person in control, fully local |
| Inspiration | Screen-aware assistants such as Clicky (sees the screen, talks, points), plus Sarvam-style Indian-language skills |
| Persona | Meena, a Common Service Centre (CSC) operator near Gaya, Bihar; citizens Priya, Ramesh and Lakshmi (fictional) |
| Phase 1 deliverable | One-page concept note, ≤ 250 words, Word or PDF, uploaded by the team captain on Cvent. **Due 18 December, 23:59** |
| Later phases | GB10 virtual masterclass; NemoClaw hands-on workshops and a jury pitch; the top 10 teams go to a 24-hour build in Bengaluru |

### Working rules for sessions

- **Branch:** `wishlabs/jolly-faraday-ieewcc` in `wishsagarks/dell-hack`. Commit and push only there. Do not open a PR unless the user asks.
- **Commit messages** end with the attribution lines the session's system reminder gives. They contain no model names or ids; neither do repo files.
- **Privacy:** never write the user's email or personal details into the repo or into external requests.
- **Sample data:** fictional only. Aadhaar numbers start with 9999 and pass the Verhoeff check; IFSC codes use the prefix `SAMP`. Never use a real person's data.
- **Practice portals** stay unbranded and labelled "practice". Never imitate a real government site.
- **Prose style** for docs: plain, short sentences.

---

## 2. Get running (new session)

```bash
cd /home/user/dell-hack
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt       # skip if .venv exists
.venv/bin/python -m pytest                                                # expect: 224 passed

# Server for the demo and E2E. The fixed date makes the sample certificate checks deterministic.
SAHAYAK_DB=var/e2e.db SAHAYAK_TODAY=2026-12-10 nohup .venv/bin/uvicorn sahayak.main:app \
  --host 127.0.0.1 --port 8765 > var/server.log 2>&1 &
curl -s 127.0.0.1:8765/api/health

node tests/e2e/demo.mjs all            # expect: "3/3 flows submitted cleanly"; outputs in tests/e2e/output/
```

- **Restart the server after editing any YAML or Python.** Data is loaded once at start-up. Before restarting: `pkill -f "uvicorn sahayak.main:app"; rm -f var/e2e.db`.
- **Playwright** is preinstalled in the cloud container. `demo.mjs` loads it with `createRequire`; do not `npm install` it.
- **Rebuild the concept note** after editing `concept-note.md`:
  ```bash
  node scripts/build_concept_note.js                                       # → submission/concept-note.docx
  cd submission && soffice --headless --convert-to pdf concept-note.docx   # → concept-note.pdf
  pdftoppm -png -r 80 concept-note.pdf /tmp/page   # look at it: must stay ONE page, ≤ 250 words
  ```

---

## 3. Status tracker

Legend: ✅ done and tested · 🟡 partly done · ⬜ not started

### 3a. Workstreams

| # | Workstream | Status | Evidence |
|---|---|---|---|
| 1 | Concept note (md, docx, pdf; one page, 220 words) | ✅ | `concept-note.md`, `submission/` |
| 2 | Brief mapping and rubric with self-score | ✅ | `docs/brief-mapping.md`, `docs/rubric.md` |
| 3 | Ontology: 25 concepts × 3 languages, 8 documents, enums, handling levels | ✅ | `sahayak/data/ontology.yaml`, `Ontology._check` |
| 4 | Services: scholarship, pension, ration card | ✅ | `services.yaml`, `test_rules.py` |
| 5 | Rule engine: formats, Verhoeff, eligibility, expiry, consistency | ✅ | `rules.py`, 48 tests |
| 6 | Language skills: transliteration, name match, amounts, intents | ✅ | `language/`, 69 tests |
| 7 | Mapper: known maps, self-heal, guards, proposals, learned maps | ✅ | `mapper.py`, 11 tests |
| 8 | Agent state machine (14 states) | ✅ | `agent.py`, 38 tests |
| 9 | Safety: buttons, field guards, injection, masking, egress | ✅ | `safety.py`, `providers.py`, 36 + API tests |
| 10 | API with token, validation, errors | ✅ | `main.py`, 22 tests |
| 11 | Overlay: shadow DOM, pointer, speech, fills, observer | ✅ | `web/overlay/sahayak.js`, E2E |
| 12 | Operator console | ✅ | `web/console/`, E2E (operator steps) |
| 13 | Three practice portals, one of them unseen | ✅ | `web/portals/` |
| 14 | Chrome extension (MV3) | 🟡 | Built; **not yet tried on a real portal** |
| 15 | E2E browser tests | ✅ | `tests/e2e/demo.mjs`, 3/3 |
| 16 | Docs: README, architecture, edge cases, this plan | ✅ | |
| 17 | Local LLM on GB10 (Sarvam-M / Sarvam 30B) | 🟡 | Adapter built and tested with a mock; **never run on a real model** |
| 18 | Local speech-to-text (IndicConformer) | 🟡 | Endpoint and push-to-talk built; **needs a wrapper server and testing** |
| 19 | Local vision model for document photos | 🟡 | Endpoint and console button built; **never run on a real model** |
| 20 | Pitch deck and timed rehearsal | ⬜ | |

### 3b. User journeys

| Journey | Status | How it is proven |
|---|---|---|
| Operator adds a citizen and documents by hand | ✅ | `test_api.py::test_create_applicant_validates_documents`; console |
| Operator adds a document from a photo (VLM) | 🟡 | 501 path tested; the real-model path is untested |
| Operator previews eligibility and facts with sources | ✅ | `GET /preview`, `test_api.py::test_invalid_aadhaar_is_flagged_not_saved_as_fact` |
| Citizen (Hindi): scholarship over 2 pages, expired certificate, group confirmation, person-only steps, submits | ✅ | E2E scholarship; `test_agent.py` |
| Citizen (Hindi): pension with split Aadhaar, CAPITAL-letters name, OTP typed by the person | ✅ | E2E pension; `test_otp_and_declaration_are_never_filled` |
| Citizen (Tamil): unseen ration form, operator approves the map, injection ignored, Tamil name transliterated | ✅ | E2E ration; `test_unknown_form_waits_for_operator_then_reuses_the_map` |
| Second citizen on a learned form: no review needed | ✅ | same test |
| Citizen corrects, skips, stops, switches language, asks for an explanation | ✅ | `test_agent.py` (section "global commands") |
| Citizen asks to be forgotten | ✅ | `test_api.py::test_forget_removes_citizen_and_scrubs_audit` |
| Maintainer adds a portal by YAML | ✅ | `pension.yaml`; `Mapper.add_map` validation test |
| Maintainer adds a language | 🟡 | Documented (architecture §13); no fourth language added yet |
| Guided session on a **real** government portal | ⬜ | Needs a test with the extension (P0) |
| Voice-only session (push-to-talk) | ⬜ | Needs a local STT model (P0) |

### 3c. API management

| Item | Status | Notes |
|---|---|---|
| 25 endpoints (citizens, documents, scan, preview, sessions, observe, reply, report, approve-map, STT, audit, maps, tools) | ✅ | Full table in architecture §6 |
| Pydantic limits on every body | ✅ | Names, languages, counts, lengths |
| Snapshot sanitising | ✅ | `Agent._sanitize`; `test_hostile_snapshot_is_bounded` |
| Error model: 410 expired, 404, 400 codes, 422, 413, 415, 501 | ✅ | `test_api.py` |
| Optional token (`X-Sahayak-Token`); health stays open | ✅ | `test_token_required_when_configured` |
| Egress guard for model URLs | ✅ | `test_egress_guard_refuses_remote_models` |
| Rate limiting | ⬜ | Not needed on a CSC LAN; add if exposed more widely |
| Per-user authentication and roles (operator vs admin) | ⬜ | P2 |
| OpenAPI docs | ✅ | FastAPI serves `/docs` automatically |
| API versioning (`/api/v1`) | ⬜ | P2, before any external client |
| Multi-worker sessions (move sessions to the store) | ⬜ | P2 |

### 3d. Algorithms

| Algorithm | Status | Known weakness | Idea to improve |
|---|---|---|---|
| Profile building by document trust order | ✅ | Trust order is global, not per concept | Per-concept trust (e.g. bank passbook first for IFSC) |
| Normalisation of 13 formats | ✅ | Dates are day-first only (correct for India) | |
| Verhoeff check on Aadhaar | ✅ | | |
| Spoken amounts (lakh/crore, ढाई, साढ़े, Tamil) | ✅ | Number words are a fixed list | Add more Tamil compound numbers |
| Devanagari → Roman | ✅ | Long vowels give "ee"/"oo" ("Suneel"); always confirmed | Use IndicXlit on GB10 when available; prefer the document's spelling |
| Tamil → Roman | ✅ | Rule-based voicing; unusual names may come out oddly | IndicXlit |
| Name match (exact/format/initials/spelling/different) | ✅ | Phonetic key tuned on a few dozen names | Larger name list for tuning |
| Intent parsing (en/hi/ta, Hinglish/Tanglish) | ✅ | Fixed word lists | Local LLM fallback for unclear replies (never for yes/no) |
| Field → concept scoring for unseen forms | ✅ | Synonym lists decide quality; "Remarks"-style fields stay unresolved (correct) | More synonyms from real portals; LLM fallback |
| Self-healing of moved fields | ✅ | Needs score ≥ 0.6 | |
| Split-field detection (Aadhaar 4+4+4) | ✅ | Aadhaar only | Mobile split into 5+5, dates split into DD/MM/YYYY |
| Eligibility and document expiry (calendar months) | ✅ | Rules are illustrative | Load official rules per state |
| Name and value consistency across documents | ✅ | | |
| Button risk classification | ✅ | Word lists; unknown buttons are never clicked (safe default) | |
| Prompt-injection detection | ✅ | Pattern based; the structural defence does not depend on it | |
| Grouping by source document (≤ 8) | ✅ | | |
| Conversation planner (state machine) | ✅ | Deterministic by design | Optional LLM "explain why" answers |

### 3e. End-user experience

| Item | Status | Notes |
|---|---|---|
| Shadow-DOM overlay, pointer glide, rings, panel dodge | ✅ | |
| Captions with masked items, flags, progress, quick replies in 3 languages | ✅ | |
| On-device text-to-speech (browser) | ✅ | Voice quality depends on the OS; Indic Parler-TTS is the upgrade |
| Push-to-talk | 🟡 | Hidden until STT is configured |
| Language picker, mute, stop (Esc), minimise | ✅ | |
| Observes typing, page changes and new fields without dropping any | ✅ | |
| Detects submission on practice portals | ✅ | |
| Detects submission on real portals | ⬜ | P1: confirmation-page detector (reference-number pattern, URL change) |
| Forms inside iframes | ⬜ | P1: `all_frames` in the extension, plus frame-aware selectors |
| Custom widgets (select2, date pickers, React selects) | ⬜ | P1 |
| Accessibility review of overlay and console (WCAG AA) | ⬜ | P2 |
| Mobile / Android | ⬜ | Roadmap |

---

## 4. Cases handled

### 4a. General cases (the main paths)

1. A known form with all documents → group confirmations → fill → person-only steps → person submits → reference spoken.
2. A known form across several pages → asks before Next → the next page is recognised → continues.
3. An unseen form → proposal → operator approves → learned map → continues and is reused.
4. A citizen not eligible → told why in their language → chooses to stop or to continue anyway (audited).
5. A missing fact → asked → validated → confirmed → filled.
6. Any language at any time: English, Hindi or Tamil, switched mid-form.

### 4b. Edge cases (52, all tested)

Full list: `docs/edge-cases.md`. Summary by area:

| Area | Count | Examples |
|---|---|---|
| Citizen and documents | 8 | Expired certificate (calendar-exact), Verhoeff failure, initials, spelling mismatch, leap-day birthday, a missing fact |
| What the person says | 13 | "nahi, Sunil Prasad", Devanagari names, ढाई लाख, three invalid tries → operator, "hmm", "ye kya hai", "phir se bolo", language switch, "Tamil Selvi" is a name, stop then yes = resume |
| The page | 18 | Renamed field (self-heal), split Aadhaar, CAPITAL-letter and DD-MM-YYYY boxes, bilingual or coded options, missing option, maxlength/pattern, overwrite, already filled, rejected fill, person edits, re-render, Next that doesn't move, OTP typed, empty page, unseen Hindi form, LLM fallback, hostile snapshot |
| Safety and privacy | 13 | Submit/Pay/OTP in 3 languages and `btnSubmit`, "Cancel payment", guarded fields, operator can't downgrade a guard, injection trap, Aadhaar never spoken or logged, forget, egress, no model, token, session expiry, control characters |

**Bugs found by tests and fixed this project** (keep these tests):
- Intent: "ye kya hai" was read as repeat. Explain is now checked before repeat.
- Expiry: 12 months plus a day was not expired. The check now uses calendar months.
- `btnSubmit` was not recognised as a submit button. camelCase is now split.
- "hmm" was taken as an answer. Filler-only replies now count as empty.
- "phir se bolo" was not understood. Speech verbs are now stripped for command matching.
- Mapper: a dataclass `field` attribute shadowed `dataclasses.field`. It is imported as `dfield`.
- Overlay: an observation was dropped while the pointer was moving. Observations are now queued.
- Overlay: the panel covered the Submit button. It now moves aside (`dodge`).
- Overlay: a Next that doesn't navigate could loop. The agent now goes back to asking.

---

## 5. Next steps (priority order)

### P0: before or at the jury pitch / 24-hour build

1. **Models on GB10.**
   - Serve Sarvam-M (or Sarvam 30B) with vLLM, then set `SAHAYAK_LLM_URL`.
   - Check that `/api/health` shows `llm: true`.
   - Rerun the ration flow, and confirm the LLM resolves labels the synonyms miss (add a test label such as "Zila" in Hindi).
2. **STT wrapper.**
   - Write a ~40-line FastAPI wrapper around AI4Bharat IndicConformer: `POST /` with multipart `audio` and `lang` → `{"text"}`.
   - Set `SAHAYAK_STT_URL` and test push-to-talk in Hindi and Tamil.
3. **Vision model.** Serve an open vision-language model, set `SAHAYAK_VLM_URL`, and try "Read from photo" on a **fictional** Aadhaar mock-up.
4. **Network proof.** During the demo, show that nothing leaves the GB10: `/api/health` reports "local-only", plus a network monitor.
5. **One real portal, read-only.** Load the extension on a public scholarship form page, let Sahayak propose a map, and stop before any login or submission. Record which edge cases appear.
6. **Pitch.** 60-second story (Meena) → 3-minute live demo (README script) → 1 minute of Q&A. Rehearse with a timer. Build a deck of 5 slides at most.
7. **NemoClaw workshop.** Learn what it offers and decide whether it fits as an orchestration or model-serving layer. Keep the deterministic safety core either way.

### P1: product robustness

- Detect submission on real portals (confirmation-page patterns, reference-number regex).
- Iframes (`all_frames: true`, frame-aware snapshot) and custom widgets (select2, React selects, date pickers).
- Per-concept document trust; split mobile and date boxes.
- IndicXlit for transliteration and Indic Parler-TTS for speech, both local.
- A fourth language (Bengali or Marathi) as data, to prove the "language = data" claim.
- More services (birth certificate, caste certificate, PM-KISAN style), with rules marked as illustrative.

### P2: scale and operations

- Sessions in SQLite (multi-worker, survive restarts); API versioning; per-operator login and roles.
- A tamper-evident audit log (hash chain); export for the CSC's records.
- A map-sharing workflow across CSCs (signed learned maps).
- WCAG AA review of the overlay and console.
- Android overlay.

---

## 6. Known limitations (say these honestly if asked)

- No model has run on GB10 yet. Everything works without one, but the "local AI" score depends on P0 items 1–3.
- Only practice portals have been tested end to end.
- Scheme rules are illustrative, not official.
- Sessions live in memory: one worker, lost on restart.
- CORS is open (`*`) for the extension, and the token is shared.
- Transliteration is rule-based ("Suneel" vs "Sunil"). It is always confirmed, never silent.

---

## 7. Decisions log

| Date | Decision | Why |
|---|---|---|
| Phase 1 | Track 2 (AI for Bharat), IT category; generic across portals instead of one domain (GST was an earlier draft) | The user's choice; broader impact; the ontology is the differentiator |
| Phase 1 | A deterministic state machine plans; the LLM is used only for open language tasks | Predictable, testable, safe; works without models |
| Phase 1 | Never click Submit, Pay or OTP buttons, even after a yes | Irreversible steps stay with the person; removes an injection risk |
| Phase 1 | The operator, not the citizen, approves maps for new forms | The operator understands forms; maps are reused for everyone |
| Phase 1 | Sarvam hosted APIs excluded; open models only | Data must not leave the device |
| Phase 1 | Rubric written by us (Dell published none) | Steers what to build; self-scored at 85/100 |
| Phase 1 | Certificate expiry by calendar months; message says "more than N months old" | Exact and honest at the boundary |

---

## 8. Gotchas (learned the hard way)

- Restart uvicorn after YAML changes; data is cached at start-up.
- Run Python scratch scripts with `PYTHONPATH=.` (or `.:tests` to reuse the conftest builders).
- In `mapper.py`, `dataclasses.field` is imported as `dfield`, because `Binding.field` is an attribute.
- The overlay must not require `isTrusted` on input events, or Playwright uploads are ignored. `st.acting` already filters Sahayak's own fills.
- `extension/sahayak.js` is gitignored. Copy it from `web/overlay/` before loading the extension.
- `pytest -q` is set in `pytest.ini`. Use `-o addopts=` to count tests with `--co`.
- The concept note must stay **≤ 250 words and one page**. Count the words after any edit.

---

## 9. Session log

| Session | What was done | Commit |
|---|---|---|
| 1 | Brief in Markdown; first concept note (GST) | `f3ad0a7`, `ca04a27`, `75d91e1` |
| 2 | Mapped to Track 2 IT; made the agent generic across portals | `0e373a0`, `04e6e92` |
| 3 | Concept note docx and PDF; full web app (back end, overlay, console, portals, extension); 224 tests + 3 E2E flows; rubric self-score; README; edge-case catalogue | `00127bd` |
| 3 (cont.) | Detailed architecture rewrite; this PLAN.md tracker | see `git log` |
