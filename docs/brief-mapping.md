# Concept Note vs. Dell Buildathon Brief

How `concept-note.md` answers each requirement in `buildathon-brief.md`.

**Track:** Track 2 · AI for Bharat
**Category (vertical):** IT
**Idea:** Sahayak, a generic screen-aware agent for India's online public services, built on a semantic ontology, with Indian-language skills that run locally.

## Format requirements

| Brief says | Our note | Status |
|---|---|---|
| Word or PDF file | Markdown now; export to `.docx`/PDF before upload | To do |
| One page | 3 short sections, fits on one page | OK |
| 250 words or less | 220 words in the three sections | OK |
| Divided into 3 sections | 1. The problem · 2. Your idea · 3. Before and after | OK |
| Uploaded by the team captain on Cvent | Captain uploads | To do |
| Deadline 18 December, 23:59 | — | To do |
| Team of 2 to 4 members | — | Confirm team |

## Section by section

| Section | Brief asks | Limit | Our words | How we answer it |
|---|---|---|---|---|
| 1. The problem | Which track? Who is affected, and what goes wrong today? | 75 | 57 | Opens with "Track 2 · AI for Bharat (IT)". **Who:** millions who must use public-service portals. **What goes wrong:** hundreds of English-only portals with different rules → reliance on middlemen, fees, rejections for misspelt names or missing documents, Aadhaar and bank details handed to strangers. |
| 2. Your idea | What will your AI agent do? | 75 | 69 | Works on any government portal: sees the screen, explains in the user's language, points, fills from documents; a semantic knowledge graph maps fields to concepts and checks eligibility and documents; never submits or pays without a yes; local on GB10. |
| 3. Before and after | One real person: what do they do today, and what changes? | 100 | 95 | **Meena**, Common Service Centre operator near Gaya. **Today:** 40 people a day, a dozen portals, retyping, rejections over name spelling, citizens can't read what's filed. **After:** fills from scanned documents, names match the Aadhaar, missing papers flagged first, explained to the citizen in Hindi, fewer rejections, more people served. |

## Track 2 fit

| Track 2 says | Where the note shows it |
|---|---|
| "Real problems faced by citizens, customers or communities" | Citizens shut out of scholarships, pensions, certificates and ration cards (section 1) |
| "Potential to make a difference across the country" | "Works on any government portal"; languages are labels in the ontology; Common Service Centres exist across India (sections 2–3) |
| Built on Dell Pro Precision with GB10, local AI | "Everything runs locally on Dell Pro Precision with GB10" (section 2) |

## How the idea maps to your three building blocks

| Your building block | In the note | In `architecture.md` |
|---|---|---|
| Semantic ontology, agentic knowledge | "A semantic knowledge graph maps every field to a concept… and checks eligibility and documents first" | Knowledge graph, portal maps, rule engine, action allowlist |
| Screen-aware agent in the style of Clicky | "Sees the screen… points where to click and fills fields" | Browser extension, page-structure parsing, overlay pointer |
| Sarvam-style language skills | "Explains each field in the user's language", "names match the Aadhaar", "in Hindi" | `listen`, `translate`, `simplify`, `transliterate`, `speak_numbers`, `speak`, on local open models |

## IT vertical: how we differ from Dell's example

The brief's IT example for Track 2 is *"An assistant that helps first-time users fill online forms and use digital payments in their own language,"* and it says **not to replicate the examples**. A generic version is even closer to it, so the differences must come across clearly in the note and the pitch:

| Dell's example | Sahayak |
|---|---|
| Helps users fill forms | **Sees the screen and points**, so the user learns the real portal |
| Help is typed or spoken | **Fills from scanned documents**, so nobody retypes them |
| Not stated | **Semantic ontology**: one agent across many portals; a new portal is a mapping, not new code |
| Not stated | **Checks eligibility and documents before submitting**, so fewer rejections |
| Not stated | **Names match the Aadhaar spelling** through transliteration, the top cause of rejections |
| Includes digital payments | **Never submits or pays**: the person always takes the final step |
| Not stated | **Runs locally on GB10**: Aadhaar, bank and document data never leave the machine |
| First-time users | Also serves **CSC operators**, who fill forms for millions of people every day |

## Words that tie the note to the brief

| Brief term | In our note |
|---|---|
| AI agent | "screen-aware voice agent" |
| Own / local language | "in the user's language", "in Hindi" |
| Real-world difference | Rejections, fees, data risk → fewer bounced applications, more people served |
| People in control (from Track 1, but the jury will value it) | "never submits or pays without a yes", "waits for their yes" |
| Local AI on GB10 | "runs locally on Dell Pro Precision with GB10" |

## Before uploading

- [ ] Confirm the team (2 to 4 members) and the captain.
- [ ] Decide the final product name (Sahayak is a placeholder and a common name in government schemes).
- [ ] Check Meena's numbers ("about 40 people a day", "a dozen portals") with a real CSC operator if you can. A real quote makes the note much stronger.
- [ ] Export to `.docx` or PDF on one page and check it still fits.
- [ ] Captain uploads on Cvent by 18 December, 23:59.
