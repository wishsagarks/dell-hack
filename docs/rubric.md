# Our Judging Rubric

Dell hasn't published a scoring rubric for this Buildathon. This one is built from the brief's own words ("real-world difference", "understands context, applies business rules and takes or recommends action, with people always in control", "potential to make a difference across the country", "build, test and push the possibilities of local AI") and from what juries of CXOs and IT leaders usually reward. We use it to decide what to build, and we score ourselves honestly against it.

| # | Criterion | Weight | What a top score looks like |
|---|---|---|---|
| 1 | **Problem and impact for Bharat** | 15 | A real, named person; a painful, frequent, costly problem; a credible path to millions of users |
| 2 | **Agentic depth** | 15 | The agent perceives, plans, uses tools, acts, checks results and recovers from failure, not just a chatbot |
| 3 | **Knowledge and reasoning (ontology)** | 15 | Decisions grounded in explicit knowledge; every flag has a reason; generalises to unseen inputs |
| 4 | **Local AI on GB10** | 10 | A clear reason the hardware matters (privacy, cost, offline); models run on the device; no hidden cloud calls |
| 5 | **Language and inclusion** | 10 | Voice-first, several Indian languages, code-mixed speech, plain wording, local number formats |
| 6 | **People in control and safety** | 10 | Irreversible steps stay with the person; prompt injection, PII and consent handled by design |
| 7 | **Working demo and robustness** | 15 | End-to-end live demo; edge cases handled; tests prove it |
| 8 | **Scalability and path to adoption** | 5 | New portals and languages are data, not code; a deployment channel (e.g. Common Service Centres) |
| 9 | **Pitch and clarity** | 5 | One story, one person, before and after; jury understands it in 60 seconds |
| | **Total** | **100** | |

## How Sahayak aims to win each criterion

| # | Our answer | Evidence in the repo |
|---|---|---|
| 1 | Citizens rejected for name spellings and missing documents; CSC operators who fill forms for millions | `concept-note.md`, persona Meena |
| 2 | Perceive → ground → plan → validate → explain → confirm → act → verify → log; retries, re-planning on page change, escalation to the operator | `sahayak/agent.py`, `tests/test_agent.py` |
| 3 | Citizen-services ontology; Field → Concept → Document chain; rule engine with reasons; mapper that reads unseen forms | `sahayak/data/ontology.yaml`, `sahayak/rules.py`, `sahayak/mapper.py` |
| 4 | Everything local; model endpoints restricted to loopback/LAN by an egress guard; works with no models at all | `sahayak/providers.py`, `/api/health` |
| 5 | English, Hindi, Tamil out of the box; Hinglish/Tanglish replies; transliteration to the Aadhaar spelling; "2 लाख 50 हज़ार" | `sahayak/language/`, `tests/test_language.py` |
| 6 | Allowlist: Submit, OTP, CAPTCHA, consent and uploads are person-only; hidden fields and page instructions ignored; Aadhaar spoken as last 4 digits only; audit log | `sahayak/safety.py`, `tests/test_safety.py` |
| 7 | Three practice portals including one never seen before; Playwright end-to-end run with screenshots; 224 tests | `web/`, `tests/e2e/`, `docs/edge-cases.md` |
| 8 | New portal = YAML map or one-time approval of a proposed map; new language = labels | `sahayak/data/portals/`, approval flow |
| 9 | Meena's story; 4-minute demo script | `README.md`, `concept-note.md` |

## Self-score

Scored after the build, against the evidence in this repo. 224 unit, agent and API tests pass, and three Playwright browser flows run end to end. Where we fall short, we say so.

| # | Criterion | Weight | Score | Why not higher |
|---|---|---|---|---|
| 1 | Problem and impact | 15 | 13 | Meena is a composite persona; we have no field interviews or measured rejection rates yet |
| 2 | Agentic depth | 15 | 13 | The loop perceives, plans, acts, verifies and recovers (fill failures, pages that don't move, re-renders, escalation). Planning is a rule-driven state machine, not an LLM planner. We chose that on purpose for predictability, but some judges may expect an LLM planner |
| 3 | Knowledge and reasoning | 15 | 14 | 25 concepts, 8 documents, 3 services. Rules always give a reason. It reads an unseen Hindi form correctly. A national rollout needs far more schemes |
| 4 | Local AI on GB10 | 10 | 6 | The egress guard and adapters are built and tested, but no model has run on GB10 yet. The demo works with no model at all. This is the biggest gap to close at the event |
| 5 | Language and inclusion | 10 | 8 | Three languages, code-mixed replies, transliteration, Indian amounts. Speech recognition needs a local model; without one the person taps or types. Tamil transliteration is rule-based and imperfect |
| 6 | People in control and safety | 10 | 10 | Person-only steps, guards an operator cannot override, injection detection, masked Aadhaar, forget-me, audit log, token, local-only models, all tested |
| 7 | Working demo and robustness | 15 | 13 | Live end-to-end flows on 3 portals, 50+ edge cases mapped to tests. Not yet tried on a real government portal |
| 8 | Scalability and adoption | 5 | 4 | A new portal is a YAML file or one approval; a new language is data. The CSC channel is named but not yet piloted |
| 9 | Pitch and clarity | 5 | 4 | One person, one before-and-after, a 4-minute script. Not yet rehearsed with a timer |
| | **Total** | **100** | **85** | |

## What moves the score most at the event

1. **Run the models on GB10 (+4):** Sarvam-M or Sarvam 30B for unseen labels, IndicConformer for push-to-talk, a vision model for document photos. Show `/api/health` with all three connected, and a network monitor showing nothing leaving the machine.
2. **One real portal, read-only (+2):** load the extension on a public scholarship portal's form page, let Sahayak propose a map, and stop before any login.
3. **Time the pitch (+1):** 60-second story, 3-minute demo, 1 minute for questions.
