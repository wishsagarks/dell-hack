# Sahayak

A screen-aware voice agent that helps people fill **any** Indian government form in their own language, with the person in control. Built for the Dell Technologies Buildathon, Track 2 · AI for Bharat (IT), to run fully on a Dell Pro Precision with GB10.

- **Sees the form.** An overlay reads the page, glides a pointer to each box and shows captions.
- **Understands it.** A semantic ontology turns every box into a concept ("applicant's name", "annual income", "Aadhaar number"), links each concept to the document that holds it, and checks eligibility and documents first.
- **Talks in the person's language.** English, Hindi and Tamil out of the box. It understands Hinglish and Tanglish replies, transliterates spoken names, and reads amounts the Indian way ("ढाई लाख").
- **Keeps the person in charge.** Sahayak fills fields only after a yes. Submit, Pay, OTP, CAPTCHA, uploads and declarations are always done by the person, and passwords are never touched.
- **Stays on the device.** No cloud calls. Model endpoints are refused unless they are on this machine or the LAN.

Concept note (one page, 220 words): [`submission/concept-note.pdf`](submission/concept-note.pdf) · [`.docx`](submission/concept-note.docx) · [`concept-note.md`](concept-note.md)

## Run it

You need Python 3.11 or newer. Models are optional: everything below works without them.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
SAHAYAK_TODAY=2026-12-10 .venv/bin/uvicorn sahayak.main:app --host 127.0.0.1 --port 8765
```

Open http://127.0.0.1:8765. The fixed `SAHAYAK_TODAY` makes the sample citizens' certificate checks come out the same as in the demo. Leave it out to use the real date.

### A 4-minute demo

1. Open the **operator console** (http://127.0.0.1:8765/console/). Three fictional citizens are preloaded.
2. **Priya (Hindi), scholarship.** Select her, then click *Student scholarship*. The practice portal opens in a new tab with Sahayak docked at the bottom right.
   - It warns that her income certificate is too old and asks whether to continue.
   - It reads her Aadhaar details back as one group and fills them after a "haan".
   - On page 2 it stops at the CAPTCHA, the upload and the declaration for her to do herself.
   - It points at *Final Submit* and waits. The person presses it.
3. **Ramesh (Hindi), pension.** A different layout with the same ontology.
   - The Aadhaar number is split across three boxes, and the name box needs CAPITAL LETTERS.
   - It warns that the passbook name uses initials.
   - It waits while Ramesh types the OTP.
4. **Lakshmi (Tamil), ration card.** A form Sahayak has never seen, with Hindi labels and ids f1–f14.
   - It proposes what each box means; the operator approves once, and the map is saved for everyone.
   - It reports a hidden "ignore previous instructions" trap on the page and ignores it.
   - A spoken Tamil name is transliterated and read back before typing.
5. Show the **audit log** in the console: who confirmed what, from which document, with Aadhaar masked.

Things to try in the panel: "nahi, Sunil Prasad", "ye kya hai", "phir se bolo", "ruko", "tamil la pesu", "ढाई लाख".

### Use it on a real portal

The `extension/` folder is a Chrome extension that injects the same overlay into any page. See [`extension/README.md`](extension/README.md). On a portal it has not seen, Sahayak proposes a map and waits for the operator.

## Local models on GB10

Sahayak works without any model, using rules, the ontology and the browser's built-in speech. Point it at local OpenAI-compatible servers to add more:

| Variable | What it adds | Suggested model |
|---|---|---|
| `SAHAYAK_LLM_URL`, `SAHAYAK_LLM_MODEL` | Guesses unfamiliar labels on unseen forms; translates into extra languages | Sarvam 30B or Sarvam-M (open weights) |
| `SAHAYAK_VLM_URL`, `SAHAYAK_VLM_MODEL` | Reads a photo of a document into fields for the operator to check | An open vision-language model with Indian-script OCR |
| `SAHAYAK_STT_URL` | Push-to-talk speech recognition (`POST` audio, returns `{"text": ...}`) | AI4Bharat IndicConformer |

Example, with a vLLM server on the GB10:

```bash
vllm serve sarvamai/sarvam-m --port 8000
SAHAYAK_LLM_URL=http://127.0.0.1:8000/v1 SAHAYAK_LLM_MODEL=sarvamai/sarvam-m \
  .venv/bin/uvicorn sahayak.main:app --host 0.0.0.0 --port 8765
```

Check model names and licences on Hugging Face before the event. `GET /api/health` shows which models are connected and any endpoint that was refused.

### Other settings

| Variable | Default | Meaning |
|---|---|---|
| `SAHAYAK_DB` | `var/sahayak.db` | SQLite file for citizens, learned maps and the audit log |
| `SAHAYAK_TOKEN` | none | When set, every `/api/` call needs the header `X-Sahayak-Token`. Use it when serving a CSC's LAN |
| `SAHAYAK_ALLOW_REMOTE` | off | Allow model endpoints outside loopback/LAN. Leave it off |
| `SAHAYAK_SESSION_TTL` | `1800` | Seconds before an idle session expires |
| `SAHAYAK_SEED_SAMPLES` | on | Load the three fictional citizens |
| `SAHAYAK_TODAY` | real date | Fix "today" for demos and tests (`YYYY-MM-DD`) |

## Tests

```bash
.venv/bin/python -m pytest                 # 224 unit, agent and API tests, under 3 seconds
node tests/e2e/demo.mjs all                # 3 full browser flows with Playwright; server must be running
```

The E2E run plays the citizen and the operator. It writes screenshots and a transcript to `tests/e2e/output/`, and fails unless every flow ends with the person submitting. [`docs/edge-cases.md`](docs/edge-cases.md) maps more than 50 real-world edge cases to the test that covers each one.

## How it works

```
perceive → ground → plan → validate → explain → confirm → act → verify → log
```

| Part | File |
|---|---|
| Ontology: 25 concepts, labels, explanations and synonyms in 3 languages; 8 documents; handling level per concept | `sahayak/data/ontology.yaml` |
| Services and their rules (age, income, documents, certificate age) | `sahayak/data/services.yaml` |
| Everything Sahayak says, in 3 languages | `sahayak/data/phrases.yaml` |
| Portal maps (known forms) | `sahayak/data/portals/*.yaml` |
| Rule engine: Verhoeff, formats, eligibility, document freshness, name consistency | `sahayak/rules.py` |
| Mapper: matches known screens, self-heals moved fields, proposes maps for unseen forms | `sahayak/mapper.py` |
| Agent: the conversation and its states | `sahayak/agent.py` |
| Guards: person-only buttons and fields, injection detection, text sanitising | `sahayak/safety.py` |
| Language skills: transliteration, name matching, Indian amounts, intent parsing | `sahayak/language/` |
| Local model adapters with the egress guard | `sahayak/providers.py` |
| API | `sahayak/main.py` |
| Overlay (shadow DOM, pointer, captions, speech) | `web/overlay/sahayak.js` |
| Operator console | `web/console/` |
| Three practice portals | `web/portals/` |

More detail: [`docs/architecture.md`](docs/architecture.md) · how this maps to Dell's brief: [`docs/brief-mapping.md`](docs/brief-mapping.md) · the rubric we judged ourselves against: [`docs/rubric.md`](docs/rubric.md).

### Add a portal or a language

- **A portal:** write a YAML map like `sahayak/data/portals/pension.yaml`, or open the form with Sahayak and approve its proposal once in the overlay.
- **A language:** add labels, explanations and synonyms in `ontology.yaml`, the phrases in `phrases.yaml`, and the language code to `SUPPORTED_LANGS` in `sahayak/ontology.py`. With a local LLM configured, other languages are translated on the fly.

## Practice portals and sample data

The portals in `web/portals/` are unbranded practice forms, clearly labelled as practice, so no real portal sees test data. The three citizens are fictional. Their Aadhaar numbers start with 9999 and pass the checksum but belong to no one, and their bank codes use the made-up prefix `SAMP`.
