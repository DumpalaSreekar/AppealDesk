# AppealDesk

**Memory that wins insurance appeals.**

AppealDesk is an insurance-appeal assistant for small clinics. A claim gets denied. AppealDesk reads the denial, recalls similar past appeals from the clinic's own memory bank in **Hindsight**, turns them into a win/loss playbook, and drafts the appeal letter. When the payer replies, the result goes back into memory. The next appeal starts from a better playbook.

Built with **Hindsight** (memory), **Groq** (`openai/gpt-oss-120b`, writing), **FastAPI** and a plain HTML/CSS/JS page.

All names, claims and amounts in this repository are fictional.

## Screenshots

| Memory ON: playbook + draft | Memory OFF: same model, no history | After "Mark as paid": playbook learns |
| --- | --- | --- |
| ![Memory ON](files/appealdesk-desktop.png) | ![Memory OFF](files/appealdesk-memory-off.png) | ![After paid](files/appealdesk-after-paid.png) |

More screenshots: [Add a denial note: the form](files/add-denial-form.png) · [a new denial and its plan](files/add-denial-result.png) · [the form on a phone](files/add-denial-mobile.png).

## The 60-second demo

1. Open the app. The denial inbox has 5 open denials. The first is **Meera Rao**, claim `NB-8841-26`, Niva Bupa, ₹31,500, denied because session notes were not attached.
2. With **Hindsight memory ON**, the agent recalls 3 past appeals for Niva Bupa + "session notes not attached" (`AP-107`, `AP-108`, `AP-109`) and shows the playbook: **2 of 3 were paid**. The winning approach: attach session notes signed by the therapist. The dead end: promise notes later. The draft uses the winning approach and lists the documents.
3. Switch memory **OFF**. The same model writes a generic "please reconsider" letter from the denial text only. No past cases, no playbook, just invoice and policy copy.
4. Switch memory **ON** again, then click **Mark as paid · ₹31,500**.
5. The result is saved to memory as a new document (`live-D-201`). The playbook now reads **3 of 4 earlier appeals paid, 75%**, and the memory panel lists `D-201` first. The recovered amount moves to ₹31,500.
6. Click **Reset demo** in the footer to clear results and reload the 19 past appeals.
7. To try a denial that is not in the demo, click **＋ Add a denial note** (see the next section).

## Add a new denial note

Click **＋ Add a denial note**, at the top right of the denial inbox. Paste the payer's note and pick the payer. The patient, service and billed amount are optional: the app reads them from the note when the fields are blank. The app reads the reason from the note by keyword rules, and the form shows what it found. If the reason is wrong, pick the correct one (or **Other reason**) before you save.

When you save, the app adds a new denial card (next free id, `D-206`, `D-207`, …) and selects it. The normal flow runs on it: recall → playbook → plan → draft letter. The draft answers that exact note and uses only its facts. It must not claim policy terms or document contents that are not in the record.

- New denials are saved in `data/state.json` under `custom_denials`. `data/clinic.json` is not changed. **Reset demo** clears them.
- Defaults when the note has no such facts: patient **New patient** (the letter says "the patient"), claim `NEW-<n>`, service **Treatment**, amount **₹0**.
- **Other reason** (reason key `other`) uses the plan `note_specific_review`: a point-by-point reply with the invoice and the policy copy as documents. For this plan the prompt tells the model not to claim any policy coverage.
- An outcome on a new denial (paid or rejected) goes into Hindsight like any other. The next draft recalls it.
- The keyword rules are simple. An unusual note can get the wrong reason. Check the reason on the card, and change it in the form if it is wrong.

## How memory works

![AppealDesk flow](docs/architecture.txt)

*(text diagram: see `docs/architecture.txt`)*

- **One bank per clinic:** the bank id is `nova-clinic-hyderabad`. Every memory read and write uses that bank id. Two clinics can never see each other's history.
- **One memory document per appeal.** Past appeals are loaded once with `retain(..., document_id="appeal-AP-107", context=..., metadata=..., tags=...)`.
- **Metadata makes memory countable.** Hindsight returns the metadata on every recalled fact. That lets the app count wins and losses instead of only reading prose.

| Metadata key | Example | Why |
| --- | --- | --- |
| `case_id` | `AP-107` | Group recalled facts into one appeal |
| `payer_key`, `reason_key` | `niva-bupa`, `notes_missing` | Guard against cross-topic recall |
| `outcome` | `paid` / `rejected` | Win/loss counts |
| `paid_amount`, `billed_amount` | `31000`, `31000` | Money recovered |
| `argument_keys` | `signed_session_notes` | Which approach was used |
| `doc_keys` | `session_notes,prescription,discharge_summary` | Which papers were enclosed |
| `source` | `past` / `live` | Seeded history vs. outcome recorded in the app |

- **Tags scope the recall:** `payer:<payer>`, `reason:<reason>`, `outcome:<outcome>`. Recall uses `tags_match="all_strict"`, so only memories that carry both the payer and reason tags come back.
- **The agent flow:** `recall` → group facts by `case_id` → playbook (wins/losses per argument and per document) → plan (best argument + documents) → Groq writes the letter from the plan and the recalled record.
- **The learning loop:** after an outcome, the app calls `retain` with `document_id="live-<denial id>"` and `source=live`. The next recall includes it, so the playbook changes. A paid result raises the winning argument's count; a rejection adds a loss.
- **No win on record?** If memory has cases but none were paid, the agent does not invent a win. It falls back to the known good approach for that denial reason and marks it as **unproven** in the UI and prompt. Example: ICICI Lombard + late filing has only a rejected past appeal.

### Recall and playbook (core code)

```python
# app/agent.py
raw = store.recall(bank, query, tags=[f"payer:{payer_key}", f"reason:{reason_key}"],
                   tags_match="all_strict", max_tokens=8192, budget="high")
cases = extract_cases(raw, denial)     # group facts by metadata["case_id"]
playbook = build_playbook(cases, denial, clinic)   # wins/losses per argument + document
```

```python
# app/data.py (retain outcome -> learning)
"metadata": {
    "source": "live", "case_id": denial["id"], "payer_key": denial["payer_key"],
    "reason_key": denial["reason_key"], "outcome": result,
    "paid_amount": str(paid_amount), "argument_keys": arg_key,
    "doc_keys": ",".join(doc_keys), "service": denial["service"],
}
```

## Run it

Requirements: Python 3.11+.

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # add your keys
python scripts/seed.py      # loads the 19 past appeals into the bank
uvicorn app.main:app --host 0.0.0.0 --port 3000
```

Open <http://localhost:3000>.

### Keys

- **Hindsight Cloud key:** <https://ui.hindsight.vectorize.io> → **Connect** → **Create API Key**. Copy it into `HINDSIGHT_API_KEY` in `.env`. Add the credit code in **Billing**.
- **Groq key:** <https://console.groq.com> → API Keys → copy into `GROQ_API_KEY`. Default model: `openai/gpt-oss-120b` (set `GROQ_MODEL` to change it).
- **Base URL:** `HINDSIGHT_BASE_URL=https://api.hindsight.ai` (default).

An inference-only Hindsight key cannot create banks or call retain/recall. The API answers `403: This API key is scoped to the inference API`.

### Modes

| Setting | Behaviour |
| --- | --- |
| No `HINDSIGHT_API_KEY` (or `MEMORY_BACKEND=local`) | Local fallback memory in `data/local_memory.json`. Same app flow, same metadata and tags. Good for offline tests. |
| `HINDSIGHT_API_KEY` set | Hindsight Cloud. Bank `nova-clinic-hyderabad` is created and seeded at startup if needed. |
| No `GROQ_API_KEY` | Drafts use the built-in letter template. |
| `GROQ_API_KEY` set | Groq writes the letter (`writer: "groq"`). If Groq fails, the app falls back to the template and says so in the UI. |

The top bar shows both modes. On startup the app seeds automatically when the bank marker (`data/.seed.json`) does not match the current mode or seed version. `python scripts/seed.py` forces a full reset: it deletes the demo bank, clears `data/state.json`, then loads all 19 past appeals again.

> Note: deleting the bank removes every live outcome stored in it. That is intended for the demo reset only.

## API

| Method + path | Body | What it does |
| --- | --- | --- |
| `GET /api/status` | – | Mode, bank id, model, count of past appeals |
| `GET /api/denials` | – | All denials (the 5 demo denials plus any added in this session) with status + session stats |
| `POST /api/denials` | `{"note": "...", "payer_key": "niva-bupa", "reason_key": "auto"}` + optional `patient`, `service`, `billed_amount` | Add a denial from a pasted note (`note` 12–4000 chars, `payer_key` must be a known payer, `reason_key` is `auto` or a known reason). Returns the new denial, `reason_key`, `reason` and `auto_detected`. |
| `POST /api/denials/{id}/draft` | `{"memory": true}` | Recall → playbook → letter. Returns plan, playbook, recalled memories, letter |
| `POST /api/denials/{id}/outcome` | `{"result": "paid"\|"rejected", "paid_amount": 31500}` | Recomputes the plan, retains the outcome in memory, stores state |
| `POST /api/reset` | – | Deletes the demo bank and live state, re-seeds 19 past appeals |

## Project layout

```
app/
  main.py       FastAPI app and endpoints
  config.py     .env settings and mode selection
  data.py       clinic.json loading, formatting, memory document builders, note reading
                (reason, claim number, service, amount) and custom denials
  memory.py     HindsightMemory + LocalMemory (same interface)
  agent.py      recall -> playbook -> plan -> letter; plan_for outcomes
  llm.py        Groq chat helper
  seed.py       seeding, marker, reset
data/
  clinic.json   19 past appeals, 5 open denials, clinic info (fictional)
  state.json    outcomes and added denials from this session (runtime)
  local_memory.json  local fallback store (runtime)
scripts/seed.py reset + seed CLI
static/         index.html, style.css, app.js
docs/           article, LinkedIn post, video script, architecture
files/          UI screenshots
```

## What was checked

- `python scripts/seed.py` loads 19 past appeals. `/api/status` reports the mode and bank id.
- Draft endpoint with memory ON for all 5 denials: recalls the matching past appeals, picks the winning argument, returns a Groq letter (160–194 words).
- Draft endpoint with memory OFF: 0 recalls, generic plan (invoice + policy copy), generic Groq letter.
- Outcome loop in the browser: `D-201` marked paid → playbook moves from **2 of 3** to **3 of 4 (75%)**, memory panel shows `D-201` as a live memory, recovered total becomes ₹31,500. Duplicate outcome returns `409`.
- Browser check at 1440 px (3 columns) and 500 px (single column). Screenshots above were taken from the running app with Hindsight Cloud live.
- Live Hindsight Cloud retain/recall was run: `python scripts/seed.py` loaded 19 past appeals, the demo recalled 3 past appeals for Meera Rao, "Mark as paid" moved the playbook from 2 of 3 to 3 of 4, and Reset restored the demo.
- Add a denial note: checked through the API and in the browser at desktop and phone size. A note with a pre-authorisation problem was read as `preauth_missing`, the draft quoted the note's call reference and claim number, and a rejected outcome was retained and recalled by the next draft. An unusual note (dental scaling) was read as `other`; its draft quoted the note and made no policy-coverage claim. A manual reason change after an odd note is still needed in some cases.

## Limitations and next steps

- Fictional data. No real clinic, claim or payer is shown.
- Denials are pasted into the app as text. OCR/parsing of payer PDFs and email is not built. Keyword rules pick the reason from the note, and they can be wrong on unusual notes.
- Single clinic, no login. Production needs user accounts and a bank per clinic enforced on the server.
- Health data is sensitive: production needs encryption, audit logs, and a data-processing agreement with Hindsight.
- The LLM only writes prose from the plan and recalled record. It never chooses the argument. A human must review and send the appeal.
- `paid_amount` defaults to the billed amount when you click "Mark as paid".

## Links

- [Hindsight agent memory on GitHub](https://github.com/vectorize-io/hindsight)
- [Hindsight documentation](https://hindsight.vectorize.io/)
- [What is agent memory? (Vectorize)](https://vectorize.io/what-is-agent-memory)
- [Groq](https://console.groq.com)
